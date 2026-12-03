package main

import (
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
	"unsafe"

	"go.mau.fi/mautrix-gmessages/pkg/libgm"
	"golang.org/x/sys/windows"
)

// The pairing keys (and Google cookies, if you paired that way) are encrypted with Windows DPAPI, so
// only your Windows account on this PC can read them. The file is useless if copied elsewhere.

func sessionPath(dir string) string { return filepath.Join(dir, "session.bin") }

func dpapi(data []byte, protect bool) ([]byte, error) {
	if len(data) == 0 {
		return nil, errors.New("empty data")
	}
	in := windows.DataBlob{Size: uint32(len(data)), Data: &data[0]}
	var out windows.DataBlob
	var err error
	if protect {
		err = windows.CryptProtectData(&in, nil, nil, 0, nil, windows.CRYPTPROTECT_UI_FORBIDDEN, &out)
	} else {
		err = windows.CryptUnprotectData(&in, nil, nil, 0, nil, windows.CRYPTPROTECT_UI_FORBIDDEN, &out)
	}
	if err != nil {
		return nil, err
	}
	defer windows.LocalFree(windows.Handle(unsafe.Pointer(out.Data)))
	return append([]byte(nil), unsafe.Slice(out.Data, out.Size)...), nil
}

func saveSession(dir string, ad *libgm.AuthData) error {
	raw, err := json.Marshal(ad)
	if err != nil {
		return err
	}
	enc, err := dpapi(raw, true)
	if err != nil {
		return err
	}
	tmp := sessionPath(dir) + ".tmp"
	if err := os.WriteFile(tmp, enc, 0o600); err != nil {
		return err
	}
	return os.Rename(tmp, sessionPath(dir))
}

func loadSession(dir string) (*libgm.AuthData, error) {
	enc, err := os.ReadFile(sessionPath(dir))
	if err != nil {
		return nil, err
	}
	raw, err := dpapi(enc, false)
	if err != nil {
		return nil, err
	}
	ad := libgm.NewAuthData()
	if err := json.Unmarshal(raw, ad); err != nil {
		return nil, err
	}
	return ad, nil
}
