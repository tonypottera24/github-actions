package coverage

import "testing"

// Leave the nonnegative return untested to exercise a fractional coverage total.
func TestNegative(t *testing.T) {
	if got := Absolute(-1); got != 1 {
		t.Fatalf("Absolute(-1) = %d, want 1", got)
	}
}
