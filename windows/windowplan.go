package main

// What the main window should do next, decided apart from the window itself so it is tested on Linux: which page
// follows a look at the server, what a click that wants a page of Claude Control does, and the last step of a sign-out.

import (
	"net/url"
	"strings"
)

// ---------------------------------------------------------------------------------------------- after a look

type followDo int

const (
	followNothing   followDo = iota
	followWake               // a wake is being followed: it says "is back" first, and opens the page itself
	followStay               // the app's own page was asked for: leave it up
	followShowBoard          // put Claude Control in the window
	followHeal               // it is in the window, and one look was missed: mend a browser error page
)

// followIn is how things stand when a look says Claude Control can be shown.
type followIn struct {
	Waking     bool   // a wake is being followed
	Held       bool   // Settings… was asked for while it could not load
	Stay       string // About and help… was asked for
	Fine       bool   // the look found nothing wrong at all
	BoardShown bool
	Missed     bool // the look before this one failed
}

type followOut struct {
	Do        followDo
	Keep      bool // the launcher stays by choice: look again calmly, not every few seconds
	ClearWake bool // how the last wake ended no longer describes a server that answers
}

// followPlan is what the window does when the server answers.
func followPlan(in followIn) followOut {
	keep := (in.Held && !in.Fine) || in.Stay != ""
	out := followOut{Keep: keep, ClearWake: !in.Waking}
	switch {
	case in.Waking:
		out.Do = followWake
	case keep:
		out.Do = followStay
	case !in.BoardShown:
		out.Do = followShowBoard
	case in.Missed:
		out.Do = followHeal
	}
	return out
}

// mayShowBoard says whether Claude Control may take the window from the app's own page. A click that asks for it
// always may. Anything automatic (a look that went well, a wake that worked) may not while About and help… is up.
func mayShowBoard(stay string, deliberate bool) bool { return deliberate || stay == "" }

// ---------------------------------------------------------------------------------------------- a click that wants a page

type goDo int

const (
	goLoad  goDo = iota // Claude Control is in the window: load the page there
	goQueue             // the app's own page is up: let go of it, remember the page, and look at the server now
	goLater             // the page is only up to keep its typing while the server is away: remember it for afterwards
)

type goOut struct {
	Do  goDo
	Ask bool // loading would lose unsent typing: ask first (mayLeave)
}

// goPlan is what a click on "Needs you", Files, a notification or a finished sign-in does to the window.
func goPlan(boardShown, draft bool, downPolls int32) goOut {
	switch {
	case !boardShown:
		return goOut{Do: goQueue}
	case draft && downPolls > 0:
		return goOut{Do: goLater}
	}
	return goOut{Do: goLoad, Ask: draft}
}

// filesJS opens Files once the page has its button (a page that is still loading gets ten seconds).
const filesJS = `(function w(n){var b=document.getElementById('sharesbtn');if(b)b.click();else if(n>0)setTimeout(w,100,n-1)})(100)`

// ---------------------------------------------------------------------------------------------- the last step of a sign-out
//
// Signing out deletes this PC's token at once. The window's own copy, the board_device cookie, can only be removed by
// script running on a page of the server (Wails has no cookie API), so when no such page is up that step is owed: the
// origin is written to the settings file (signOutDebt), and paid on the first load there, before the page shows.

// signOutParam marks the one load that pays the debt. The page script (signOutStartJS) sees it as the document starts.
const signOutParam = "ccw_signout"

// owes says whether the cookie for origin is still to be removed.
func owes(debt, at string) bool { return debt != "" && sameOrigin(at, debt) }

// loadURL is the address to load for u: while the cookie for origin is owed, a page of origin carries the mark.
func loadURL(u, origin, debt string) string {
	if !owes(debt, origin) || !sameOrigin(u, origin) {
		return u
	}
	p, err := url.Parse(u)
	if err != nil {
		p, _ = url.Parse(strings.TrimRight(origin, "/") + "/")
	}
	q := p.Query()
	q.Set(signOutParam, "1")
	p.RawQuery = q.Encode()
	return p.String()
}

// cookieGoneMsg is what the page says once it has removed the cookie.
const cookieGoneMsg = "ccw:cookiegone"

// cookiePaid is the debt after a message: cleared only by the page of the owed origin itself, as its top document.
func cookiePaid(debt, msg, src, top string) string {
	if msg == cookieGoneMsg && src != "" && src == top && owes(debt, src) {
		return ""
	}
	return debt
}

// debtAfterSignIn: a new sign-in at origin puts a new cookie there, so nothing is owed there any more (and paying
// later would sign the new one out). A debt for another address is kept.
func debtAfterSignIn(debt, origin string) string {
	if owes(debt, origin) {
		return ""
	}
	return debt
}

// signOutNote is what the app's own page says about a sign-out that is not finished: never more than has been done.
func signOutNote(debt, origin string) string {
	switch {
	case debt == "":
		return ""
	case owes(debt, origin):
		return "Signed out on this PC. The window still holds its sign-in cookie: it is removed the next time Claude Control opens here, before the page shows."
	}
	return "The window still holds a sign-in cookie for " + hostOnly(debt) + ", the address used before. It is removed if you change back to that address and open Claude Control."
}

const expireCookieJS = `document.cookie='board_device=; Max-Age=0; Path=/; Secure; SameSite=Strict';try{sessionStorage.removeItem('ccw_ck')}catch(e){}`

// signOutStartJS is part of the page script (pageJS), which runs as each document starts, after its check that the
// page is the server's: on the marked load it removes the cookie, tells the app, hides the page and loads it again
// without the mark. The server rendered that first answer for the old cookie, so it must never be shown.
const signOutStartJS = `if(window===window.top&&/[?&]` + signOutParam + `=1(&|$)/.test(location.search)){
  try{document.documentElement.style.visibility='hidden'}catch(e){}
  try{` + expireCookieJS + `;post('` + cookieGoneMsg + `')}catch(e){}
  try{var u=new URL(location.href);u.searchParams.delete('` + signOutParam + `');location.replace(u.href)}catch(e){location.replace('/')}
  return}
`

// signOutNowJS removes the cookie from a page of origin that is already up, tells the app, and loads the page again.
// On any other page it does nothing, and says nothing. It runs once for each sign-in of a window (cookieJS clears the
// flag), so a page whose answer never reaches the app is not loaded again and again.
func signOutNowJS(origin string) string {
	return `(function(){try{if(location.origin!==` + jsString(origin) + `||window!==window.top)return;` +
		`if(sessionStorage.getItem('ccw_out'))return;sessionStorage.setItem('ccw_out','1');` + expireCookieJS +
		`;window.chrome.webview.postMessage('` + cookieGoneMsg + `');location.reload()}catch(e){}})()`
}
