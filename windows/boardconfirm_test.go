package main

import (
	"strings"
	"testing"
)

func TestBoardChangeFlags(t *testing.T) {
	const mbTypeMask = 0xf  // the button set
	const mbDefMask = 0xf00 // which button is the default
	if BoardChangeFlags&mbTypeMask != 1 {
		t.Errorf("want OK and Cancel buttons, got flags %#x", BoardChangeFlags)
	}
	if BoardChangeFlags&mbDefMask != 0x100 {
		t.Errorf("Cancel (the second button) must be the default, got flags %#x", BoardChangeFlags)
	}
	if IDOK != 1 {
		t.Error("only OK (1) may confirm; Cancel and Esc return 2")
	}
	got := BoardChangeText("https://a.example", "https://b.example")
	if !strings.Contains(got, "https://a.example") || !strings.Contains(got, "https://b.example") {
		t.Errorf("text should name both addresses: %q", got)
	}
}
