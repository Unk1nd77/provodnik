// Package price считает цены.
package price

import "fmt"

// WithTax возвращает цену с налогом в копейках.
func WithTax(net, ratePercent int64) (int64, error) {
	if ratePercent < 0 {
		return 0, fmt.Errorf("ставка %d: отрицательная", ratePercent)
	}
	return net + net*ratePercent/100, nil
}
