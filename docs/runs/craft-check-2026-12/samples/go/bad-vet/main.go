package main

import (
	"fmt"
	"log/slog"
	"os"

	"example.com/shop/internal/price"
)

func main() {
	p, err := price.WithTax(1000, 20)
	if err != nil {
		slog.Error("цена", "err", err)
		os.Exit(1)
	}
	slog.Info("цена", "p", p)
	fmt.Printf("%d\n", "x")
}
