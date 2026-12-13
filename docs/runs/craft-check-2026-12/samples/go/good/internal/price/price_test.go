package price

import "testing"

func TestWithTax(t *testing.T) {
	cases := []struct {
		name      string
		net, rate int64
		want      int64
		wantErr   bool
	}{
		{"обычная", 1000, 20, 1200, false},
		{"отрицательная", 1000, -1, 0, true},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			got, err := WithTax(c.net, c.rate)
			if (err != nil) != c.wantErr || got != c.want {
				t.Fatalf("WithTax(%d, %d) = %d, %v", c.net, c.rate, got, err)
			}
		})
	}
}
