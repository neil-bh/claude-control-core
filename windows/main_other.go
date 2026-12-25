//go:build !windows

package main

import (
	"fmt"
	"os"
)

// Claude Control for Windows is a Windows program; on any other system the package only builds (for its tests).
func main() {
	fmt.Fprintln(os.Stderr, "Claude Control for Windows runs on Windows; build it with windows/tools/build")
	os.Exit(2)
}
