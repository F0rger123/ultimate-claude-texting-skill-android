package main

import (
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"regexp"
	"sort"
	"strconv"
	"strings"
	"sync"
	"time"
)

// textlink never opens the message database. Sharing one SQLite file between this program and the
// Python side corrupted it once, so the two only exchange small JSON files in a "live" folder:
//
//	live/inbox/    textlink writes each new text and event here; Python files them into messages.db
//	live/outbox/   Python writes an approved send here, after every check passed
//	live/sending/  textlink moves a send here before sending (so it can only go out once)
//	live/results/  textlink writes whether each send worked; Python records it
//	live/state.json, live/sent.log, live/after.txt   status, daily count, backfill start
//
// Every file is written to a temporary name and renamed, so a reader never sees half a file.

type Store struct {
	root  string
	mu    sync.Mutex
	state map[string]string
	seen  map[string]bool
	seq   int64
}

func openStore(dir string) (*Store, error) {
	root := filepath.Join(dir, "live")
	for _, d := range []string{"inbox", "outbox", "sending", "results"} {
		if err := os.MkdirAll(filepath.Join(root, d), 0o700); err != nil {
			return nil, err
		}
	}
	s := &Store{root: root, state: map[string]string{}, seen: map[string]bool{}}
	if b, err := os.ReadFile(filepath.Join(root, "state.json")); err == nil {
		_ = json.Unmarshal(b, &s.state)
	}
	return s, nil
}

func nowMs() int64 { return time.Now().UnixMilli() }

func writeAtomic(path string, data []byte) error {
	tmp := path + ".tmp"
	if err := os.WriteFile(tmp, data, 0o600); err != nil {
		return err
	}
	return os.Rename(tmp, path)
}

func (s *Store) drop(kind string, payload map[string]any) error {
	s.mu.Lock()
	s.seq++
	name := fmt.Sprintf("%d-%06d-%s.json", nowMs(), s.seq, kind)
	s.mu.Unlock()
	payload["type"] = kind
	b, err := json.Marshal(payload)
	if err != nil {
		return err
	}
	return writeAtomic(filepath.Join(s.root, "inbox", name), b)
}

var digits = regexp.MustCompile(`\d`)

// normalize matches textassist/phone.py normalize.
func normalize(raw string) string {
	s := strings.TrimSpace(raw)
	if s == "" {
		return ""
	}
	if strings.Contains(s, "@") {
		return strings.ToLower(s)
	}
	d := strings.Join(digits.FindAllString(s, -1), "")
	switch {
	case d == "":
		return strings.ToLower(s)
	case strings.HasPrefix(s, "+"):
		return "+" + d
	case len(d) <= 8:
		return d
	case len(d) == 10:
		return "+1" + d
	default:
		return "+" + d
	}
}

func threadKey(nums []string) string {
	set := map[string]bool{}
	for _, n := range nums {
		if n != "" {
			set[n] = true
		}
	}
	out := make([]string, 0, len(set))
	for n := range set {
		out = append(out, n)
	}
	sort.Strings(out)
	return strings.Join(out, ",")
}

func (s *Store) audit(action string, detail map[string]any) {
	_ = s.drop("audit", map[string]any{"action": action, "detail": detail, "ts": nowMs()})
}

func (s *Store) setMeta(key, value string) {
	s.mu.Lock()
	defer s.mu.Unlock()
	if s.state[key] == value {
		return
	}
	s.state[key] = value
	b, _ := json.Marshal(s.state)
	_ = writeAtomic(filepath.Join(s.root, "state.json"), b)
}

func (s *Store) meta(key string) string {
	s.mu.Lock()
	defer s.mu.Unlock()
	return s.state[key]
}

type Msg struct {
	ID, ConvID, Address, Direction, Body, Kind string
	Participants                               []string
	TsMs                                       int64
	HasMedia                                   bool
}

// insertMessage hands one message to the Python side. The same message id is only written once per run;
// Python also skips anything already in the database.
func (s *Store) insertMessage(m Msg) (bool, error) {
	s.mu.Lock()
	if s.seen[m.ID] {
		s.mu.Unlock()
		return false, nil
	}
	s.seen[m.ID] = true
	s.mu.Unlock()
	err := s.drop("message", map[string]any{"id": m.ID, "thread_key": threadKey(m.Participants), "address": m.Address,
		"direction": m.Direction, "ts": m.TsMs, "body": m.Body, "kind": m.Kind, "has_media": m.HasMedia})
	return err == nil, err
}

func (s *Store) saveConversation(id, tk, name string, group bool, kind string, parts map[string]string) {
}

// backfillAfter: texts older than this are already in the database (Python writes it).
func (s *Store) backfillAfter() int64 {
	b, err := os.ReadFile(filepath.Join(s.root, "after.txt"))
	if err == nil {
		if v, err := strconv.ParseInt(strings.TrimSpace(string(b)), 10, 64); err == nil {
			return v
		}
	}
	return nowMs() - 3*24*3600_000
}

type OutItem struct {
	ID      int64  `json:"id"`
	DraftID *int64 `json:"draft_id"`
	To      string `json:"to"`
	Body    string `json:"body"`
	file    string
}

// claimNext takes the oldest approved send and moves it to sending/, so it can never go out twice.
func (s *Store) claimNext() (*OutItem, error) {
	entries, err := os.ReadDir(filepath.Join(s.root, "outbox"))
	if err != nil {
		return nil, err
	}
	var names []string
	for _, e := range entries {
		if strings.HasSuffix(e.Name(), ".json") {
			names = append(names, e.Name())
		}
	}
	sort.Strings(names)
	for _, n := range names {
		src, dst := filepath.Join(s.root, "outbox", n), filepath.Join(s.root, "sending", n)
		if err := os.Rename(src, dst); err != nil {
			continue
		}
		b, err := os.ReadFile(dst)
		if err != nil {
			return nil, err
		}
		var it OutItem
		if err := json.Unmarshal(b, &it); err != nil || it.ID == 0 {
			_ = os.Remove(dst)
			return nil, errors.New("unreadable outbox file " + n)
		}
		it.file = dst
		return &it, nil
	}
	return nil, nil
}

func (s *Store) finish(it *OutItem, err error) {
	res := map[string]any{"id": it.ID, "ok": err == nil, "at": nowMs()}
	if err != nil {
		res["error"] = err.Error()
	} else {
		f, _ := os.OpenFile(filepath.Join(s.root, "sent.log"), os.O_CREATE|os.O_APPEND|os.O_WRONLY, 0o600)
		if f != nil {
			fmt.Fprintln(f, nowMs())
			f.Close()
		}
	}
	b, _ := json.Marshal(res)
	_ = writeAtomic(filepath.Join(s.root, "results", fmt.Sprintf("%d.json", it.ID)), b)
	_ = os.Remove(it.file)
}

func (s *Store) sentSince(ms int64) int {
	b, err := os.ReadFile(filepath.Join(s.root, "sent.log"))
	if err != nil {
		return 0
	}
	n := 0
	for _, line := range strings.Fields(string(b)) {
		if v, err := strconv.ParseInt(line, 10, 64); err == nil && v >= ms {
			n++
		}
	}
	return n
}
