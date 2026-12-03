package main

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"os"
	"os/exec"
	"path/filepath"
	"regexp"
	"strings"
	"sync"
	"time"

	"github.com/rs/zerolog"
	"github.com/skip2/go-qrcode"
	"go.mau.fi/mautrix-gmessages/pkg/libgm"
	"go.mau.fi/mautrix-gmessages/pkg/libgm/events"
	"go.mau.fi/mautrix-gmessages/pkg/libgm/gmproto"
	"go.mau.fi/util/exhttp"
	"google.golang.org/protobuf/proto"
)

// Hard limits that hold even if the Python side or its settings are wrong.
const (
	maxSendsPerDay = 60
	maxBodyChars   = 1000
	sendPoll       = 3 * time.Second
	cookieCheck    = time.Minute
)

func logger(dir string) zerolog.Logger {
	f, err := os.OpenFile(filepath.Join(dir, "textlink.log"), os.O_CREATE|os.O_APPEND|os.O_WRONLY, 0o600)
	if err != nil {
		return zerolog.Nop()
	}
	// Info level: connection events only. Message text and numbers are never logged.
	return zerolog.New(f).With().Timestamp().Logger().Level(zerolog.InfoLevel)
}

func newClient(ad *libgm.AuthData, log zerolog.Logger) *libgm.Client {
	return libgm.NewClient(ad, nil, log, exhttp.SensibleClientSettings)
}

// ── Pairing ──────────────────────────────────────────────────────────────────────────────────────

func pairQR(ctx context.Context, dir string) error {
	log := logger(dir)
	cli := newClient(libgm.NewAuthData(), log)
	done := make(chan *gmproto.PairedData, 1)
	cb := func(d *gmproto.PairedData) { done <- d }
	cli.PairCallback.Store(&cb)
	cli.SetEventHandler(func(any) {})
	if err := cli.FetchConfig(ctx); err != nil {
		return fmt.Errorf("could not reach Google Messages: %w", err)
	}
	qr, err := cli.StartLogin(ctx)
	if err != nil {
		return err
	}
	// A new file for each code: the photo viewer keeps the old one open, so it can't be overwritten.
	var shown []string
	defer func() {
		for _, f := range shown {
			_ = os.Remove(f)
		}
	}()
	show := func(data string) error {
		png := filepath.Join(dir, fmt.Sprintf("pair-qr-%d.png", len(shown)+1))
		shown = append(shown, png)
		if err := qrcode.WriteFile(data, qrcode.Medium, 512, png); err != nil {
			return err
		}
		return exec.Command("cmd", "/c", "start", "", png).Start()
	}
	if err := show(qr); err != nil {
		return err
	}
	fmt.Println("A QR code opened on screen.")
	fmt.Println("On your phone: Google Messages > your profile picture > Device pairing > QR code scanner. Scan it.")
	for tries := 0; tries < 20; tries++ {
		select {
		case <-done:
			cli.Disconnect()
			// Give the phone a moment to save the pairing before reconnecting.
			time.Sleep(3 * time.Second)
			if err := saveSession(dir, cli.AuthData); err != nil {
				return err
			}
			st, _ := openStore(dir)
			if st != nil {
				st.audit("live_paired", map[string]any{"method": "qr"})
			}
			fmt.Println("Paired. Start it with: textlink run")
			return nil
		case <-time.After(30 * time.Second):
			qr, err = cli.RefreshPhoneRelay()
			if err != nil {
				return err
			}
			if err := show(qr); err != nil {
				return err
			}
			fmt.Println("New QR code (the old one expired).")
		case <-ctx.Done():
			return ctx.Err()
		}
	}
	return errors.New("timed out waiting for the QR scan")
}

var (
	wantedCookies   = []string{"SID", "HSID", "SSID", "APISID", "SAPISID", "OSID", "__Secure-1PSIDTS"}
	requiredCookies = wantedCookies[:6]
	// NAME=value inside a Cookie header or a copied cURL command.
	cookiePair = regexp.MustCompile(`(?:^|[\s;'"^])(SID|HSID|SSID|APISID|SAPISID|OSID|__Secure-1PSIDTS)=([^;\s'"^]+)`)
)

// readCookies takes whatever was pasted into the file and keeps only the cookies pairing needs:
// JSON ({"SID": "..."} or a cookie-export list), a copied cURL command or Cookie header, or rows copied
// from Chrome's cookie table (name, tab, value). Everything else in the file is ignored.
func readCookies(path string) (map[string]string, error) {
	raw, err := os.ReadFile(path)
	if err != nil {
		return nil, err
	}
	out := parseCookies(string(raw))
	for _, k := range requiredCookies {
		if v := out[k]; v == "" || v == "paste here" {
			return nil, fmt.Errorf("cookie %s was not found in the file (see docs/LIVE_SETUP.md)", k)
		}
	}
	return out, nil
}

func parseCookies(text string) map[string]string {
	text = strings.TrimPrefix(text, string(rune(0xFEFF)))
	keep := func(m map[string]string) map[string]string {
		out := map[string]string{}
		for _, k := range wantedCookies {
			if v := strings.TrimSpace(m[k]); v != "" {
				out[k] = v
			}
		}
		return out
	}
	var obj map[string]string
	if json.Unmarshal([]byte(text), &obj) == nil {
		return keep(obj)
	}
	var list []struct{ Name, Value string }
	if json.Unmarshal([]byte(text), &list) == nil {
		m := map[string]string{}
		for _, c := range list {
			m[c.Name] = c.Value
		}
		return keep(m)
	}
	m := map[string]string{}
	for _, line := range strings.Split(text, "\n") {
		f := strings.Split(strings.TrimRight(line, "\r"), "\t")
		if len(f) >= 2 {
			m[strings.TrimSpace(f[0])] = f[1]
		}
	}
	for _, p := range cookiePair.FindAllStringSubmatch(text, -1) {
		if m[p[1]] == "" {
			m[p[1]] = p[2]
		}
	}
	return keep(m)
}

func pairGoogle(ctx context.Context, dir, cookieFile string) error {
	cookies, err := readCookies(cookieFile)
	if err != nil {
		return err
	}
	ad := libgm.NewAuthData()
	ad.SetCookies(cookies)
	cli := newClient(ad, logger(dir))
	cli.SetEventHandler(func(any) {})
	if err := cli.FetchConfig(ctx); err != nil {
		return fmt.Errorf("could not reach Google Messages: %w", err)
	}
	pctx, cancel := context.WithTimeout(ctx, 5*time.Minute)
	defer cancel()
	err = cli.DoGaiaPairing(pctx, func(emoji string) {
		fmt.Printf("\nOn your phone, Google Messages will ask you to confirm. Tap this emoji:  %s\n\n", emoji)
	})
	if err != nil {
		return fmt.Errorf("pairing failed: %w", err)
	}
	time.Sleep(3 * time.Second)
	cli.Disconnect()
	if err := saveSession(dir, cli.AuthData); err != nil {
		return err
	}
	// The cookies are now inside the encrypted session; the plain copy is deleted.
	_ = os.Remove(cookieFile)
	if st, _ := openStore(dir); st != nil {
		st.audit("live_paired", map[string]any{"method": "google"})
	}
	fmt.Println("Paired. The cookies file was deleted. Start it with: textlink run")
	return nil
}

func unpair(ctx context.Context, dir string) error {
	ad, err := loadSession(dir)
	if err == nil && ad.IsGoogleAccount() {
		cli := newClient(ad, logger(dir))
		_ = cli.UnpairGaia(ctx)
	}
	_ = os.Remove(sessionPath(dir))
	fmt.Println("Unpaired on this PC. Also check Google Messages > Device pairing on the phone.")
	return nil
}

func status(dir string) error {
	_, err := loadSession(dir)
	paired := err == nil
	fmt.Printf("Paired:        %v\n", paired)
	if st, err := openStore(dir); err == nil {
		fmt.Printf("Connection:    %s\n", orDash(st.meta("live_status")))
		fmt.Printf("Last text:     %s\n", orDash(st.meta("live_last_message")))
		fmt.Printf("Last event:    %s\n", orDash(st.meta("live_last_event")))
	}
	return nil
}

func orDash(s string) string {
	if s == "" {
		return "-"
	}
	return s
}

// ── Running ──────────────────────────────────────────────────────────────────────────────────────

type linker struct {
	dir   string
	cli   *libgm.Client
	st    *Store
	log   zerolog.Logger
	mu    sync.Mutex
	convs map[string]*gmproto.Conversation
	sims  map[string]*gmproto.SIMCard
	after int64 // backfilled messages older than this are already in the database
}

func run(ctx context.Context, dir string) error {
	ad, err := loadSession(dir)
	if err != nil {
		return fmt.Errorf("not paired yet: run `textlink pair` first (%w)", err)
	}
	st, err := openStore(dir)
	if err != nil {
		return err
	}
	if fresh := takeFreshCookies(dir); fresh != nil {
		if ad.Cookies == nil {
			ad.Cookies = map[string]string{}
		}
		for k, v := range fresh {
			ad.Cookies[k] = v
		}
		_ = saveSession(dir, ad)
	}
	l := &linker{dir: dir, st: st, log: logger(dir), convs: map[string]*gmproto.Conversation{}, sims: map[string]*gmproto.SIMCard{}}
	l.after = st.backfillAfter()
	l.cli = newClient(ad, l.log)
	l.cli.SetEventHandler(l.onEvent)
	if err := l.cli.FetchConfig(ctx); err != nil {
		l.log.Warn().Err(err).Msg("fetch config failed")
	}
	if err := l.cli.Connect(ctx); err != nil {
		st.setMeta("live_status", "could not connect: "+err.Error())
		return err
	}
	defer l.cli.Disconnect()
	st.setMeta("live_status", "connected "+time.Now().Format(time.RFC3339))
	st.audit("live_connected", nil)
	fmt.Println("Connected. New texts are being saved. Press Ctrl+C to stop.")
	go l.history(ctx)
	// Catch up on recent conversations, including photos missed while the link was down.
	go func() {
		select {
		case <-ctx.Done():
		case <-time.After(15 * time.Second):
			l.backfill(ctx)
		}
	}()
	t := time.NewTicker(sendPoll)
	defer t.Stop()
	keep := time.NewTicker(cookieCheck)
	defer keep.Stop()
	for {
		select {
		case <-ctx.Done():
			st.setMeta("live_status", "stopped "+time.Now().Format(time.RFC3339))
			return nil
		case <-t.C:
			l.sendNext(ctx)
		case <-keep.C:
			l.keepSignedIn()
		}
	}
}

// takeFreshCookies reads (and removes) cookies left in live/cookies.json, if any.
func takeFreshCookies(dir string) map[string]string {
	path := filepath.Join(dir, "live", "cookies.json")
	b, err := os.ReadFile(path)
	if err != nil {
		return nil
	}
	_ = os.Remove(path)
	var fresh map[string]string
	if json.Unmarshal(b, &fresh) != nil || fresh["SID"] == "" || fresh["SAPISID"] == "" {
		return nil
	}
	return fresh
}

// keepSignedIn saves the sign-in cookies Google rotated (they only lived in memory before, which let the
// saved copy go stale), and takes fresh cookies if a new sign-in left them in live/cookies.json.
func (l *linker) keepSignedIn() {
	if fresh := takeFreshCookies(l.dir); fresh != nil {
		{
			l.cli.AuthData.CookiesLock.Lock()
			if l.cli.AuthData.Cookies == nil {
				l.cli.AuthData.Cookies = map[string]string{}
			}
			for k, v := range fresh {
				l.cli.AuthData.Cookies[k] = v
			}
			l.cli.AuthData.CookiesLock.Unlock()
			l.st.audit("live_cookies_refreshed", nil)
			if strings.HasPrefix(l.st.meta("live_status"), "error") {
				// The listen loop gave up on the old cookies. Save, then exit so the restart loop reconnects.
				_ = saveSession(l.dir, l.cli.AuthData)
				l.st.setMeta("live_status", "reconnecting with a fresh sign-in")
				os.Exit(4)
			}
		}
	}
	if err := saveSession(l.dir, l.cli.AuthData); err != nil {
		l.log.Err(err).Msg("saving session failed")
	}
}

func (l *linker) onEvent(evt any) {
	l.st.setMeta("live_last_event", time.Now().Format(time.RFC3339))
	switch e := evt.(type) {
	case *gmproto.Conversation:
		l.remember(e)
	case *libgm.WrappedMessage:
		l.save(e.Message)
	case *gmproto.Settings:
		l.mu.Lock()
		for _, s := range e.GetSIMCards() {
			l.sims[s.GetSIMParticipant().GetID()] = s
		}
		l.mu.Unlock()
	case *events.AuthTokenRefreshed:
		if err := saveSession(l.dir, l.cli.AuthData); err != nil {
			l.log.Err(err).Msg("saving refreshed session failed")
		}
	case *events.GaiaLoggedOut, *gmproto.RevokePairData:
		l.st.setMeta("live_status", "LOGGED OUT: pair again with textlink pair")
		l.st.audit("live_logged_out", nil)
	case *events.ListenFatalError:
		l.st.setMeta("live_status", "error: "+e.Error.Error())
		l.st.audit("live_error", map[string]any{"error": e.Error.Error()})
	case *events.PhoneNotResponding:
		l.st.setMeta("live_status", "phone not responding (offline or asleep?)")
	case *events.PhoneRespondingAgain, *events.ListenRecovered:
		l.st.setMeta("live_status", "connected "+time.Now().Format(time.RFC3339))
	case *events.HackySetActiveMayFail:
		// Google Messages for web was opened somewhere else. Take the session back.
		go func() { _ = l.cli.SetActiveSession(context.Background()) }()
	}
}

func (l *linker) remember(c *gmproto.Conversation) {
	l.mu.Lock()
	l.convs[c.GetConversationID()] = c
	l.mu.Unlock()
	parts := map[string]string{}
	var others []string
	for _, p := range c.GetParticipants() {
		n := normalize(firstNonEmpty(p.GetID().GetNumber(), p.GetFormattedNumber()))
		if p.GetIsMe() {
			continue
		}
		parts[p.GetID().GetParticipantID()] = n
		others = append(others, n)
	}
	l.st.saveConversation(c.GetConversationID(), threadKey(others), c.GetName(), c.GetIsGroupChat(), kindOf(c), parts)
}

func (l *linker) conversation(id string) *gmproto.Conversation {
	l.mu.Lock()
	c := l.convs[id]
	l.mu.Unlock()
	if c != nil {
		return c
	}
	c, err := l.cli.GetConversation(context.Background(), id)
	if err != nil {
		return nil
	}
	l.remember(c)
	return c
}

func kindOf(c *gmproto.Conversation) string {
	if c.GetType() == gmproto.ConversationType_RCS {
		return "rcs"
	}
	return "sms"
}

func firstNonEmpty(a ...string) string {
	for _, s := range a {
		if s != "" {
			return s
		}
	}
	return ""
}

func (l *linker) save(m *gmproto.Message) {
	status := m.GetMessageStatus().GetStatus().String()
	var dir string
	switch m.GetMessageStatus().GetStatus() {
	case gmproto.MessageStatusType_INCOMING_COMPLETE, gmproto.MessageStatusType_INCOMING_DELIVERED, gmproto.MessageStatusType_INCOMING_DISPLAYED:
		dir = "in"
	case gmproto.MessageStatusType_OUTGOING_COMPLETE, gmproto.MessageStatusType_OUTGOING_DELIVERED, gmproto.MessageStatusType_OUTGOING_DISPLAYED:
		dir = "out"
	default:
		_ = status // sending, failed, deleted, group notices: not saved
		return
	}
	c := l.conversation(m.GetConversationID())
	if c == nil {
		return
	}
	var others []string
	var me string
	byPID := map[string]string{}
	for _, p := range c.GetParticipants() {
		if p.GetIsMe() {
			if me == "" {
				me = normalize(firstNonEmpty(p.GetID().GetNumber(), p.GetFormattedNumber()))
			}
			continue
		}
		n := normalize(firstNonEmpty(p.GetID().GetNumber(), p.GetFormattedNumber()))
		byPID[p.GetID().GetParticipantID()] = n
		others = append(others, n)
	}
	addr := ""
	if dir == "in" {
		addr = byPID[m.GetParticipantID()]
	}
	if addr == "" && len(others) > 0 {
		addr = others[0]
	}
	// A note-to-self thread (texting your own number) has no other participants: file it under your own number.
	if len(others) == 0 && me != "" {
		others = []string{me}
		addr = me
	}
	var body []string
	media := false
	for _, info := range m.GetMessageInfo() {
		if mc := info.GetMessageContent(); mc != nil && mc.GetContent() != "" {
			body = append(body, mc.GetContent())
		}
		if mc := info.GetMediaContent(); mc != nil {
			media = true
			l.fetchMedia(m.GetMessageID(), m.GetTimestamp()/1000, mc)
		}
	}
	ts := m.GetTimestamp() / 1000 // microseconds to milliseconds
	added, err := l.st.insertMessage(Msg{ID: m.GetMessageID(), Address: addr, Direction: dir, Body: strings.Join(body, "\n"),
		Kind: kindOf(c), Participants: others, TsMs: ts, HasMedia: media})
	if err != nil {
		l.log.Err(err).Msg("saving message failed")
		return
	}
	if added {
		l.st.setMeta("live_last_message", time.UnixMilli(ts).Format(time.RFC3339))
	}
}

// backfill catches up on texts since the last phone export, from the 50 most recent conversations.
func (l *linker) backfill(ctx context.Context) {
	resp, err := l.cli.ListConversations(ctx, &gmproto.ListConversationsRequest{Count: 50, Folder: gmproto.ListConversationsRequest_INBOX})
	if err != nil {
		l.log.Warn().Err(err).Msg("listing conversations failed")
		return
	}
	n := 0
	for _, c := range resp.GetConversations() {
		l.remember(c)
		last := c.GetLastMessageTimestamp() / 1000
		// Conversations with nothing new are skipped, except recent ones (photos may have been missed).
		if last <= l.after && time.Since(time.UnixMilli(last)) > 48*time.Hour {
			continue
		}
		msgs, err := l.cli.FetchMessages(ctx, c.GetConversationID(), 50, nil)
		if err != nil {
			continue
		}
		for _, m := range msgs.GetMessages() {
			if m.GetTimestamp()/1000 > l.after {
				l.save(m)
				n++
				continue
			}
			// Already filed: still grab recent photos that were missed (fetchMedia skips files it already has).
			for _, info := range m.GetMessageInfo() {
				if mc := info.GetMediaContent(); mc != nil && !l.haveMedia(m.GetMessageID()) {
					l.fetchMedia(m.GetMessageID(), m.GetTimestamp()/1000, mc)
				}
			}
		}
	}
	l.st.audit("live_backfill", map[string]any{"conversations": len(resp.GetConversations()), "messages_seen": n})
}

// ── Sending ──────────────────────────────────────────────────────────────────────────────────────

func killed(dir string) bool {
	_, err := os.Stat(filepath.Join(dir, "KILL_SWITCH"))
	return err == nil
}

func (l *linker) sendNext(ctx context.Context) {
	if killed(l.dir) {
		return
	}
	it, err := l.st.claimNext()
	if err != nil || it == nil {
		return
	}
	err = l.send(ctx, it)
	l.st.finish(it, err)
	detail := map[string]any{"outbox": it.ID, "to": it.To, "ok": err == nil}
	if it.DraftID != nil {
		detail["draft"] = *it.DraftID
	}
	if err != nil {
		detail["error"] = err.Error()
	}
	l.st.audit("live_send", detail)
}

func (l *linker) send(ctx context.Context, it *OutItem) error {
	body := strings.TrimSpace(it.Body)
	switch {
	case body == "":
		return errors.New("empty text")
	case len([]rune(body)) > maxBodyChars:
		return errors.New("text too long")
	case l.st.sentSince(nowMs()-24*3600_000) >= maxSendsPerDay:
		return fmt.Errorf("daily limit of %d texts reached", maxSendsPerDay)
	}
	to := normalize(it.To)
	if !strings.HasPrefix(to, "+") || len(to) < 11 {
		return errors.New("not a full phone number (short codes and emails are never texted)")
	}
	resp, err := l.cli.GetOrCreateConversation(ctx, &gmproto.GetOrCreateConversationRequest{
		Numbers: []*gmproto.ContactNumber{{MysteriousInt: 2, Number: to, Number2: to}},
	})
	if err != nil {
		return fmt.Errorf("could not open the conversation: %w", err)
	}
	c := resp.GetConversation()
	if c == nil {
		return errors.New("no conversation returned")
	}
	l.remember(c)
	l.mu.Lock()
	sim := l.sims[c.GetDefaultOutgoingID()]
	l.mu.Unlock()
	if sim == nil {
		sim = c.GetSimCard()
	}
	tmp := fmt.Sprintf("textassist-%d-%d", it.ID, time.Now().UnixNano())
	req := &gmproto.SendMessageRequest{
		ConversationID: c.GetConversationID(),
		MessagePayload: &gmproto.MessagePayload{
			TmpID:          tmp,
			ConversationID: c.GetConversationID(),
			ParticipantID:  c.GetDefaultOutgoingID(),
			TmpID2:         tmp,
			MessageInfo: []*gmproto.MessageInfo{{
				Data: &gmproto.MessageInfo_MessageContent{MessageContent: &gmproto.MessageContent{Content: body}},
			}},
		},
		SIMPayload: sim.GetSIMData().GetSIMPayload(),
		TmpID:      tmp,
	}
	out, err := l.cli.SendMessage(ctx, req)
	if err != nil {
		return err
	}
	if out.GetStatus() != gmproto.SendMessageResponse_SUCCESS {
		return fmt.Errorf("phone refused the text (%s)", out.GetStatus())
	}
	return nil
}

// Photo and file downloads. Only recent attachments (last 14 days) under 25 MB are saved, to
// live/media/<message id>-<n>.<ext>, so Claude can look at photos people send. Nothing is uploaded anywhere.
const (
	mediaMaxBytes = 25 << 20
	mediaMaxAge   = 14 * 24 * time.Hour
)

var unsafeName = regexp.MustCompile(`[^A-Za-z0-9._-]+`)

func mediaExt(mime string) string {
	switch strings.ToLower(mime) {
	case "image/jpeg", "image/jpg":
		return ".jpg"
	case "image/png":
		return ".png"
	case "image/gif":
		return ".gif"
	case "image/webp":
		return ".webp"
	case "image/heic", "image/heif":
		return ".heic"
	case "video/mp4":
		return ".mp4"
	case "video/3gpp":
		return ".3gp"
	case "audio/amr":
		return ".amr"
	case "audio/mp4", "audio/m4a":
		return ".m4a"
	case "application/pdf":
		return ".pdf"
	}
	return ".bin"
}

func (l *linker) fetchMedia(msgID string, tsMs int64, mc *gmproto.MediaContent) {
	if time.Since(time.UnixMilli(tsMs)) > mediaMaxAge {
		return
	}
	if (mc.GetMediaID() == "" || len(mc.GetDecryptionKey()) == 0) && mc.GetThumbnailMediaID() != "" && len(mc.GetThumbnailDecryptionKey()) > 0 {
		thumb := proto.Clone(mc).(*gmproto.MediaContent)
		thumb.MediaID, thumb.DecryptionKey = mc.GetThumbnailMediaID(), mc.GetThumbnailDecryptionKey()
		mc = thumb
		l.log.Info().Msg("media: using thumbnail")
	}
	if (mc.GetMediaID() == "" || len(mc.GetDecryptionKey()) == 0) && len(mc.GetMediaData()) > 0 {
		dir := filepath.Join(l.dir, "live", "media")
		_ = os.MkdirAll(dir, 0o700)
		path := filepath.Join(dir, unsafeName.ReplaceAllString(msgID, "_")+"-0"+mediaExt(mc.GetMimeType()))
		if err := writeAtomic(path, mc.GetMediaData()); err == nil {
			l.log.Info().Str("mime", mc.GetMimeType()).Msg("media saved (small inline preview only)")
		}
		return
	}
	if mc.GetMediaID() == "" || len(mc.GetDecryptionKey()) == 0 {
		l.log.Info().Int("inline_bytes", len(mc.GetMediaData())).Bool("has_thumb", mc.GetThumbnailMediaID() != "").Bool("has_id", mc.GetMediaID() != "").Bool("has_key", len(mc.GetDecryptionKey()) > 0).
			Str("mime", mc.GetMimeType()).Msg("media skipped: not downloadable yet")
		return
	}
	if mc.GetSize() > mediaMaxBytes {
		l.log.Info().Int64("size", mc.GetSize()).Msg("media skipped: too big")
		return
	}
	dir := filepath.Join(l.dir, "live", "media")
	base := unsafeName.ReplaceAllString(msgID, "_")
	for n := 0; n < 20; n++ {
		path := filepath.Join(dir, fmt.Sprintf("%s-%d%s", base, n, mediaExt(mc.GetMimeType())))
		if _, err := os.Stat(path); err == nil {
			continue
		}
		go func(path string) {
			if err := l.downloadTo(path, mc); err != nil {
				l.log.Warn().Err(err).Msg("media download failed")
			} else {
				l.log.Info().Str("mime", mc.GetMimeType()).Msg("media saved")
			}
		}(path)
		return
	}
}

func (l *linker) downloadTo(path string, mc *gmproto.MediaContent) error {
	if err := os.MkdirAll(filepath.Dir(path), 0o700); err != nil {
		return err
	}
	ctx, cancel := context.WithTimeout(context.Background(), 2*time.Minute)
	defer cancel()
	rc, err := l.cli.DownloadMedia(ctx, mc.GetMediaID(), mc.GetDecryptionKey())
	if err != nil {
		return err
	}
	defer rc.Close()
	data, err := io.ReadAll(io.LimitReader(rc, mediaMaxBytes+1))
	if err != nil {
		return err
	}
	if len(data) > mediaMaxBytes {
		return errors.New("attachment too big")
	}
	return writeAtomic(path, data)
}

func (l *linker) haveMedia(msgID string) bool {
	m, _ := filepath.Glob(filepath.Join(l.dir, "live", "media", unsafeName.ReplaceAllString(msgID, "_")+"-*"))
	return len(m) > 0
}
