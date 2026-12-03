// textlink: the always-on link between your Google Messages account and the local message database.
//
// It hands every new text (SMS, MMS and RCS) to the Python side as it arrives and sends only what the
// Python side has already approved and put in the outbox. It has no network server of its own,
// so nothing on the internet or your home network can talk to it.
//
//	textlink pair            show a QR code to scan with Google Messages (Device pairing)
//	textlink pair --google   pair with your Google account instead (cookies from a file you make)
//	textlink run             stay connected: save incoming texts, send approved ones
//	textlink status          is it paired, and when did it last hear from the phone
//	textlink diag            does Google still list the paired phone (no message content is read)
//	textlink unpair          forget the pairing on this PC
package main

import (
	"context"
	"fmt"
	"os"
	"os/signal"
	"path/filepath"
	"syscall"
)

func dataDir() string {
	if d := os.Getenv("TEXTASSIST_HOME"); d != "" {
		return d
	}
	base := os.Getenv("LOCALAPPDATA")
	if base == "" {
		h, _ := os.UserHomeDir()
		base = filepath.Join(h, ".local", "share")
	}
	return filepath.Join(base, "ClaudeAndroidTexting")
}

func main() {
	if len(os.Args) < 2 {
		fmt.Println("Usage: textlink pair [--google COOKIES.json] | run | status | diag | unpair")
		os.Exit(2)
	}
	dir := dataDir()
	if err := os.MkdirAll(dir, 0o700); err != nil {
		fail(err)
	}
	ctx, stop := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	defer stop()

	var err error
	switch os.Args[1] {
	case "pair":
		if len(os.Args) >= 4 && os.Args[2] == "--google" {
			err = pairGoogle(ctx, dir, os.Args[3])
		} else if len(os.Args) == 3 && os.Args[2] == "--google" {
			err = fmt.Errorf("give the cookies file: textlink pair --google cookies.json (see docs/LIVE_SETUP.md)")
		} else {
			err = pairQR(ctx, dir)
		}
	case "run":
		err = run(ctx, dir)
	case "status":
		err = status(dir)
	case "diag":
		err = diag(ctx, dir)
	case "unpair":
		err = unpair(ctx, dir)
	default:
		err = fmt.Errorf("unknown command %q", os.Args[1])
	}
	if err != nil {
		fail(err)
	}
}

func fail(err error) {
	fmt.Fprintln(os.Stderr, "Error:", err)
	os.Exit(1)
}
