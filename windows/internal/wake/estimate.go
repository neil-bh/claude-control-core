package wake

import (
	"fmt"
	"time"
)

// How long the server takes to come back after Wake the Server. It cannot say whether it is asleep or switched off, so
// that is a guess from how long ago this PC last reached it; each real wake then corrects the time for its kind.
const (
	DefaultSleep    = 30 * time.Second
	DefaultOff      = 2 * time.Minute
	DefaultOffAfter = 150 * time.Minute
	minEstimate     = 5 * time.Second
	maxEstimate     = 10 * time.Minute
)

// Estimates are the times to expect. A zero field means "not known": the default is used.
type Estimates struct {
	Sleep    time.Duration // from asleep to answering
	Off      time.Duration // from switched off to answering
	OffAfter time.Duration // not reached for this long: probably switched off, not asleep
}

func sane(d, def time.Duration) time.Duration {
	if d < minEstimate || d > maxEstimate {
		return def
	}
	return d
}

// Filled puts the defaults in for anything missing or absurd. Off is never shorter than Sleep.
func (e Estimates) Filled() Estimates {
	e.Sleep = sane(e.Sleep, DefaultSleep)
	e.Off = max(sane(e.Off, DefaultOff), e.Sleep)
	if e.OffAfter <= 0 {
		e.OffAfter = DefaultOffAfter
	}
	return e
}

// ProbablyOff guesses whether the server is switched off. Never reached (zero) or a clock that went back: asleep.
func (e Estimates) ProbablyOff(lastSeen, now time.Time) bool {
	return !lastSeen.IsZero() && now.Sub(lastSeen) >= e.Filled().OffAfter
}

// Progress is what to show this long after the signal went.
type Progress struct {
	Off     bool          // now treated as starting from switched off
	Left    time.Duration // until the estimate; 0 when overdue
	Over    time.Duration // past the estimate; 0 until overdue
	Part    float64       // 0..1 of the way there; stays under 1 until it really answers
	Overdue bool
}

// At is the progress after elapsed. A wake guessed as sleep that outlasts its estimate becomes a start from off.
func (e Estimates) At(off bool, elapsed time.Duration) Progress {
	e = e.Filled()
	elapsed = max(elapsed, 0)
	if !off && elapsed >= e.Sleep && e.Off > e.Sleep {
		off = true
	}
	total := e.Sleep
	if off {
		total = e.Off
	}
	p := Progress{Off: off, Left: max(total-elapsed, 0), Over: max(elapsed-total, 0), Overdue: elapsed >= total}
	p.Part = min(float64(elapsed)/float64(total), 0.97)
	return p
}

// GiveUp is when to stop waiting: well past a start from off, and never under three minutes.
func (e Estimates) GiveUp() time.Duration {
	return max(2*e.Filled().Off, 3*time.Minute)
}

// Clock is the countdown's text, rounded up to a second: "1:05".
func Clock(d time.Duration) string {
	s := int((max(d, 0) + time.Second - 1) / time.Second)
	return fmt.Sprintf("%d:%02d", s/60, s%60)
}

// About is a length of time as people say it: "25 seconds", "1 minute", "1½ minutes".
func About(d time.Duration) string {
	if d < 55*time.Second {
		n := max(int((d+2500*time.Millisecond)/(5*time.Second))*5, 5)
		return fmt.Sprintf("%d seconds", n)
	}
	halves := int((d + 15*time.Second) / (30 * time.Second))
	whole, half := halves/2, ""
	if halves%2 == 1 {
		half = "½"
	}
	if halves == 2 {
		return "1 minute"
	}
	return fmt.Sprintf("%d%s minutes", whole, half)
}

// Phase is which part of a wake the page shows.
type Phase string

const (
	Sending Phase = "send" // the signal is going out
	Waiting Phase = "wait" // counting down
	Overdue Phase = "over" // past the longer estimate, still trying
	Back    Phase = "back" // it answered
)

// View is the wait as the page shows it. Title and Note change only when the phase or the guess does, never every
// second, so a screen reader is not talked over.
type View struct {
	Phase Phase
	Title string
	Note  string
	Clock string  // "0:24" to go, "+0:20" over; "" when there is nothing to count
	Part  float64 // how full the ring is, 0..1
}

// ViewSending is the first second or two.
func ViewSending(name string) View {
	return View{Phase: Sending, Title: "Waking " + name, Note: "Sending the wake signal…"}
}

// ViewBack is the moment before Claude Control opens.
func ViewBack(name string) View {
	return View{Phase: Back, Title: name + " is back", Note: "Opening Claude Control…", Part: 1}
}

// View words the progress. Asleep or switched off is only a guess, so it says "probably" or "looks".
func (e Estimates) View(name string, off bool, elapsed time.Duration) View {
	e = e.Filled()
	p := e.At(off, elapsed)
	v := View{Phase: Waiting, Title: "Waking " + name, Clock: Clock(p.Left), Part: p.Part}
	switch {
	case p.Overdue:
		return View{Phase: Overdue, Title: "Taking longer than usual", Note: "Still trying. Some starts take a few minutes.",
			Clock: "+" + Clock(p.Over.Truncate(time.Second)), Part: 1}
	case p.Off && !off:
		v.Title, v.Note = "Starting "+name, "Not back yet, so it was probably switched off. About "+About(e.Off-e.Sleep)+" more."
	case p.Off:
		v.Title, v.Note = "Starting "+name, "It looks switched off, so this takes about "+About(e.Off)+"."
	default:
		v.Note = "It was probably asleep. Back in about " + About(e.Sleep) + "."
	}
	return v
}

// TrayLabel is the tray row while waking. The time moves in steps of five seconds, so the row is not redrawn every second.
func (e Estimates) TrayLabel(off bool, elapsed time.Duration) string {
	p := e.At(off, elapsed)
	if p.Overdue {
		return TraySending + " taking longer than usual"
	}
	const step = 5 * time.Second
	return TraySending + " about " + Clock((p.Left+step-1)/step*step)
}

// TraySending is the tray row while the signal goes out.
const TraySending = "Waking the server…"
