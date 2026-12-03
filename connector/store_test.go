package main

import (
	"encoding/json"
	"os"
	"path/filepath"
	"testing"
)

func TestNormalizeMatchesPython(t *testing.T) {
	cases := map[string]string{"(202) 555-0142": "+12025550142", "12025550142": "+12025550142", "+44 20 7946 0958": "+442079460958", "22000": "22000", "A@B.com": "a@b.com"}
	for in, want := range cases {
		if got := normalize(in); got != want {
			t.Errorf("normalize(%q) = %q, want %q", in, got, want)
		}
	}
}

func TestMailboxNeverTouchesDatabaseAndClaimsOnce(t *testing.T) {
	dir := t.TempDir()
	st, err := openStore(dir)
	if err != nil {
		t.Fatal(err)
	}
	m := Msg{ID: "1", Address: "+12025550142", Direction: "in", Body: "hi", Kind: "rcs", Participants: []string{"+12025550142"}, TsMs: 1000}
	if ok, _ := st.insertMessage(m); !ok {
		t.Fatal("first message should be written")
	}
	if ok, _ := st.insertMessage(m); ok {
		t.Fatal("same id twice should be skipped")
	}
	files, _ := os.ReadDir(filepath.Join(dir, "live", "inbox"))
	if len(files) != 1 {
		t.Fatalf("inbox files = %d", len(files))
	}
	if _, err := os.Stat(filepath.Join(dir, "messages.db")); err == nil {
		t.Fatal("textlink must never create or open messages.db")
	}
	b, _ := json.Marshal(map[string]any{"id": 7, "to": "+12025550142", "body": "test"})
	os.WriteFile(filepath.Join(dir, "live", "outbox", "00000007.json"), b, 0o600)
	a, _ := st.claimNext()
	again, _ := st.claimNext()
	if a == nil || a.ID != 7 || again != nil {
		t.Fatal("a send must be claimed exactly once")
	}
	st.finish(a, nil)
	if st.sentSince(0) != 1 {
		t.Fatal("sent count")
	}
	if _, err := os.Stat(filepath.Join(dir, "live", "results", "7.json")); err != nil {
		t.Fatal("result file missing")
	}
}
func TestParseCookiesFromAnyPaste(t *testing.T) {
	want := map[string]string{"SID": "s1", "HSID": "h1", "SSID": "ss1", "APISID": "a1", "SAPISID": "sa1", "OSID": "o1"}
	curl := `curl 'https://messages.google.com/web/' -H 'accept: */*' -b 'NID=x; SID=s1; __Secure-1PSID=no; HSID=h1; SSID=ss1; APISID=a1; SAPISID=sa1; OSID=o1; __Secure-3PAPISID=no'`
	table := "NID\tzz\t.google.com\nSID\ts1\t.google.com\nHSID\th1\nSSID\tss1\nAPISID\ta1\nSAPISID\tsa1\nOSID\to1\tmessages.google.com\n__Secure-1PSID\tno\n"
	header := "cookie: SID=s1; HSID=h1; SSID=ss1; APISID=a1; SAPISID=sa1; OSID=o1"
	for name, in := range map[string]string{"curl": curl, "table": table, "header": header, "json": `{"SID":"s1","HSID":"h1","SSID":"ss1","APISID":"a1","SAPISID":"sa1","OSID":"o1","junk":"x"}`} {
		got := parseCookies(in)
		for k, v := range want {
			if got[k] != v {
				t.Errorf("%s: %s = %q, want %q", name, k, got[k], v)
			}
		}
		if len(got) != len(want) {
			t.Errorf("%s: kept extra cookies: %d", name, len(got))
		}
	}
}
