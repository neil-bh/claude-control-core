package main

// The address-change confirmation is a plain Windows message box with OK and Cancel, Cancel the default (so Enter or a
// stray click keeps the old address). The numbers are the Win32 values, kept here (no Windows import) so a test on Linux
// can check them.
const (
	mbOKCancel     = 0x1
	mbIconQuestion = 0x20
	mbDefButton2   = 0x100 // the second button, Cancel, is the one Enter presses
	mbSystemModal  = 0x1000

	// BoardChangeFlags are the MessageBox flags for the address-change question.
	BoardChangeFlags uint32 = mbOKCancel | mbIconQuestion | mbDefButton2 | mbSystemModal
	// IDOK is what MessageBox returns for OK; Cancel, Esc and the close box return 2.
	IDOK int32 = 1
)

// BoardChangeText is the question the box asks.
func BoardChangeText(next, current string) string {
	return "Use " + next + " instead of " + current + "?\n\nOnly press OK if you typed this address. " +
		"Claude Control restarts and you sign in again on the new address."
}
