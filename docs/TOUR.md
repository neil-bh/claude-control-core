# Tour

Most pictures here are the real board running in demo mode (`/?demo=1`), so the sessions and figures are made up.
To see it yourself, follow the [quick start](../README.md#quick-start). The pictures under
[In the Windows app](#in-the-windows-app) are captures of the app in everyday use, with the project names, the
questions and the owner's picture changed.

## Overview

Every session and whether it is working, idle or waiting on you; a banner when one needs an answer; helpers and
their runs; a timeline of the last hours; a live feed of what just happened.

<img src="images/screenshots/overview.png" alt="The Overview in demo mode, dark style: count tiles, usage rings, the Orbits view of seven sessions, a six-hour timeline, the session list and the live feed" width="880">

The pictures on this page use the dark style. The same page in the light style:

<img src="images/screenshots/overview-light.png" alt="The same Overview in the light style" width="880">

## On a phone

<img src="images/screenshots/overview-phone.png" alt="The Overview on a phone, dark style: count tiles, usage rings, the session list, the Ask box and a tab bar with Sessions, Map, Timeline, Search and Focus" width="300">

## Office view

The sessions as desks, full window. Orbits and Tower are the other two views.

<img src="images/screenshots/office-view.png" alt="The Office view, dark style: seven robots at desks, some working and some asleep, with speech bubbles for what each is doing and dotted lines for messages between sessions" width="880">

## Usage

The 5-hour and weekly Claude limits, burn rate and projections, per project and model.

<img src="images/screenshots/usage.png" alt="The Usage sheet with demo data: 59% of the 5-hour limit used, burn rate, the projection at reset, pace, and a chart of use against an even pace" width="880">

## Files

Hand a file to a session, or take one from it, without pasting it into a chat.

<img src="images/screenshots/files.png" alt="The Files app in demo mode: the From Claude list with one shared page, filters by kind and project, an Upload button and storage figures" width="880">

## Secrets

Hand a credential to a session, or take one from it. A secret is revealed once, then it is gone.

<img src="images/screenshots/secrets.png" alt="The Secrets app in demo mode with nothing waiting: tabs For Owner, To Claude and Activity, and a New secret button" width="880">

## In the Windows app

The same pages in a window of their own. These three are the real app, with names changed.

<img src="images/screenshots/overview-windows.png" alt="Claude Control for Windows, dark style: a banner with one session's question and an Answer button, count tiles, usage rings, the Tower view of eight sessions as robots in a building, and the session list with three sessions waiting" width="880">

The Overview with the Tower view: three sessions wait in the control room, two work in the workshop, three are idle.

<img src="images/screenshots/tower-view.png" alt="The Tower view in a window of its own: a cut-away building with a workshop for working sessions, a control room for sessions waiting on you, a charging bay for idle ones and a lounge, each robot labelled with its session" width="880">

Tower, detached into its own window. Orbits and Office detach the same way.

<img src="images/screenshots/session-page.png" alt="One session's page: the question it is waiting on, how full its context is, a robot holding a question mark in the Now panel, helpers, and a live feed of turns and notes" width="700">

One session's page: what it asked, its context, its helpers and its feed.

The app also puts your usage beside the clock as two number tiles, weekly on the left and 5-hour on the right:

<img src="images/screenshots/tray-icons.png" alt="An illustration, not a screenshot: a drawn Windows taskbar with Claude Control's two tray tiles, the 5-hour tooltip, the tray menu, and a legend of the tile states: quiet, working, needs you, past 50%, past 70%, limit reached, cannot reach Claude Control and no reading" width="880">

This one is an illustration, not a screenshot: the tiles, the tooltip and the menu rows are produced by the app's own
code, placed on a drawn taskbar with sample figures.

## Not pictured

- **The web terminal** for each session (through `ttyd`), docked beside the page, with a message box, history, key row
  and voice. It needs `ttyd` and a live session, so demo mode cannot show it.
- **The Android app**, with widgets, Android Auto and a Wake button, and the Windows app's Wake button and
  notifications. See [the apps](APPS.md).
