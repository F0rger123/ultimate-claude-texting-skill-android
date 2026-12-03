package main

import (
	"context"
	"fmt"
	"os"

	"github.com/rs/zerolog"
)

// diag prints whether Google still lists the paired phone. No message content is read.
func diag(ctx context.Context, dir string) error {
	ad, err := loadSession(dir)
	if err != nil {
		return err
	}
	log := zerolog.New(os.Stdout).Level(zerolog.DebugLevel)
	cli := newClient(ad, log)
	cli.SetEventHandler(func(any) {})
	fmt.Printf("google=%v dest_reg=%s dest_phone=%d\n", ad.IsGoogleAccount(), ad.DestRegID, ad.DestPhoneID)
	ok, err := cli.PairedPhoneRegistered(log.WithContext(ctx))
	fmt.Println("paired phone registered:", ok, err)
	other, err := cli.HasOtherGaiaPhone(log.WithContext(ctx))
	fmt.Println("newer phone on account:", other, err)
	return nil
}
