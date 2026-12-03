package main

import (
	"context"
	"encoding/json"
	"os"
	"path/filepath"
	"time"

	"go.mau.fi/mautrix-gmessages/pkg/libgm/gmproto"
)

// Full history, pulled through the phone with no cable: every conversation (inbox and archive), then
// every message in each, 50 at a time, gently (one request at a time with a pause). Progress is saved
// in live/history.json, so a restart carries on where it stopped instead of starting over.

const historyPause = 400 * time.Millisecond

type historyProgress struct {
	Done          map[string]bool `json:"done"`
	ContactsDone  bool            `json:"contacts_done"`
	Finished      bool            `json:"finished"`
	Conversations int             `json:"conversations"`
	Messages      int             `json:"messages"`
}

func (l *linker) progressPath() string { return filepath.Join(l.dir, "live", "history.json") }

func (l *linker) loadProgress() *historyProgress {
	p := &historyProgress{Done: map[string]bool{}}
	if b, err := os.ReadFile(l.progressPath()); err == nil {
		_ = json.Unmarshal(b, p)
		if p.Done == nil {
			p.Done = map[string]bool{}
		}
	}
	return p
}

func (l *linker) saveProgress(p *historyProgress) {
	b, _ := json.Marshal(p)
	_ = writeAtomic(l.progressPath(), b)
}

func (l *linker) history(ctx context.Context) {
	p := l.loadProgress()
	if p.Finished {
		return
	}
	wait := func() bool {
		select {
		case <-ctx.Done():
			return false
		case <-time.After(historyPause):
			return true
		}
	}
	// Retry until the phone answers; it may be asleep when we start.
	retry := func(fn func() error) bool {
		for delay := 30 * time.Second; ; {
			if err := fn(); err == nil {
				return true
			} else {
				l.log.Warn().Err(err).Msg("history request failed, will retry")
			}
			select {
			case <-ctx.Done():
				return false
			case <-time.After(delay):
			}
			if delay < 10*time.Minute {
				delay *= 2
			}
		}
	}

	if !p.ContactsDone {
		var resp *gmproto.ListContactsResponse
		if !retry(func() (err error) { resp, err = l.cli.ListContacts(ctx); return }) {
			return
		}
		for _, c := range resp.GetContacts() {
			n := normalize(firstNonEmpty(c.GetNumber().GetNumber(), c.GetNumber().GetNumber2()))
			if n == "" {
				continue
			}
			_ = l.st.drop("contact", map[string]any{"id": c.GetContactID(), "name": firstNonEmpty(c.GetName(), c.GetNameAgain()), "number": n})
		}
		p.ContactsDone = true
		l.saveProgress(p)
	}

	var convs []*gmproto.Conversation
	for _, folder := range []gmproto.ListConversationsRequest_Folder{gmproto.ListConversationsRequest_INBOX, gmproto.ListConversationsRequest_ARCHIVE} {
		var cursor *gmproto.Cursor
		for {
			var resp *gmproto.ListConversationsResponse
			if !retry(func() (err error) {
				resp, err = l.cli.ListConversations(ctx, &gmproto.ListConversationsRequest{Count: 100, Folder: folder, Cursor: cursor})
				return
			}) {
				return
			}
			convs = append(convs, resp.GetConversations()...)
			if len(resp.GetConversations()) == 0 || resp.GetCursor() == nil || resp.GetCursor().GetLastItemID() == "" {
				break
			}
			if cursor != nil && resp.GetCursor().GetLastItemID() == cursor.GetLastItemID() {
				break
			}
			cursor = resp.GetCursor()
			if !wait() {
				return
			}
		}
	}
	p.Conversations = len(convs)
	l.st.setMeta("history", "pulling "+itoa(len(convs))+" conversations")

	for i, c := range convs {
		id := c.GetConversationID()
		if p.Done[id] {
			continue
		}
		l.remember(c)
		var cursor *gmproto.Cursor
		for page := 0; page < 5000; page++ {
			var resp *gmproto.ListMessagesResponse
			if !retry(func() (err error) { resp, err = l.cli.FetchMessages(ctx, id, 50, cursor); return }) {
				return
			}
			for _, m := range resp.GetMessages() {
				l.save(m)
				p.Messages++
			}
			next := resp.GetCursor()
			if len(resp.GetMessages()) == 0 || next == nil || next.GetLastItemID() == "" ||
				(cursor != nil && next.GetLastItemID() == cursor.GetLastItemID()) {
				break
			}
			cursor = next
			if !wait() {
				return
			}
		}
		p.Done[id] = true
		l.saveProgress(p)
		l.st.setMeta("history", "conversation "+itoa(i+1)+" of "+itoa(len(convs))+", "+itoa(p.Messages)+" messages read")
	}
	p.Finished = true
	l.saveProgress(p)
	l.st.setMeta("history", "finished: "+itoa(len(convs))+" conversations, "+itoa(p.Messages)+" messages read")
	l.st.audit("live_history_done", map[string]any{"conversations": len(convs), "messages": p.Messages})
}

func itoa(n int) string { return fmtInt(int64(n)) }

func fmtInt(n int64) string {
	b, _ := json.Marshal(n)
	return string(b)
}
