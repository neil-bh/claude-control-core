package app.claudecontrol

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import app.claudecontrol.update.UpdateRoute
import app.claudecontrol.update.UpdateRoute.Route

/** 1.1.0: an update keeps Android Auto working by going through UnknownAuto whenever it is on the phone. */
class UpdateRouteTest {
    @Test fun unknownAutoWinsWhetherOrNotTheAppMayInstall() {
        assertEquals(Route.THROUGH_UNKNOWN_AUTO, UpdateRoute.choose(unknownAuto = true, mayInstall = true))
        assertEquals(Route.THROUGH_UNKNOWN_AUTO, UpdateRoute.choose(unknownAuto = true, mayInstall = false))
    }

    @Test fun withoutUnknownAutoTheAppInstallsItselfOrAsksFirst() {
        assertEquals(Route.SELF, UpdateRoute.choose(unknownAuto = false, mayInstall = true))
        assertEquals(Route.ASK_PERMISSION, UpdateRoute.choose(unknownAuto = false, mayInstall = false))
    }

    @Test fun eachRouteSaysWhatItMeansForAndroidAuto() {
        assertEquals("Installs through UnknownAuto so Android Auto keeps showing it.", UpdateRoute.explain(Route.THROUGH_UNKNOWN_AUTO))
        for (r in listOf(Route.SELF, Route.ASK_PERMISSION)) assertTrue(UpdateRoute.explain(r).contains("Android Auto may stop showing"))
    }

    @Test fun unknownAutosIdsMatchItsManifest() {
        // GitMag/UnknownAuto: package com.mag.unknownauto, exported .InstallActivity taking ACTION_VIEW content:// APKs
        assertEquals("com.mag.unknownauto", UpdateRoute.UNKNOWN_AUTO)
        assertEquals("com.mag.unknownauto.InstallActivity", UpdateRoute.UNKNOWN_AUTO_ACTIVITY)
        assertEquals("application/vnd.android.package-archive", UpdateRoute.APK_TYPE)
    }
}
