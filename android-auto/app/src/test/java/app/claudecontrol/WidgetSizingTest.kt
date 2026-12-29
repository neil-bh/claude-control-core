package app.claudecontrol

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import app.claudecontrol.glance.GlanceKind
import app.claudecontrol.glance.WidgetSizing

class WidgetSizingTest {
    @Test fun tallestStepIsTodaysLook() {
        assertEquals(5, WidgetSizing.maxRows(GlanceKind.SESSIONS))
        assertEquals(3, WidgetSizing.maxRows(GlanceKind.NEEDS))
        assertEquals(3, WidgetSizing.maxRows(GlanceKind.FEED))
        assertEquals(5, WidgetSizing.rows(GlanceKind.SESSIONS, 400f))
        assertEquals(3, WidgetSizing.rows(GlanceKind.NEEDS, 250f))
    }

    @Test fun shorterWidgetsShowFewerRows() {
        assertEquals(2, WidgetSizing.rows(GlanceKind.SESSIONS, 110f))
        assertEquals(3, WidgetSizing.rows(GlanceKind.SESSIONS, 120f))
        assertEquals(4, WidgetSizing.rows(GlanceKind.SESSIONS, 214f))
        assertEquals(1, WidgetSizing.rows(GlanceKind.FEED, 70f))
        assertEquals(2, WidgetSizing.rows(GlanceKind.NEEDS, 100f))
    }

    @Test fun rowsNeverDecreaseWithHeight() {
        for (k in listOf(GlanceKind.NEEDS, GlanceKind.SESSIONS, GlanceKind.FEED)) {
            var last = 0
            for (h in 0..400 step 5) {
                val r = WidgetSizing.rows(k, h.toFloat())
                assertTrue("$k at $h", r >= last && r >= 1)
                last = r
            }
        }
    }

    @Test fun singleLayoutKindsHaveNoVariants() {
        for (k in listOf(GlanceKind.REPLY, GlanceKind.STRIP, GlanceKind.SERVER)) {
            assertEquals(0, WidgetSizing.rows(k, 100f))
            assertTrue(WidgetSizing.breakpoints(k).isEmpty())
        }
    }

    @Test fun breakpointsAscendAndMapToDistinctRows() {
        for (k in listOf(GlanceKind.NEEDS, GlanceKind.SESSIONS, GlanceKind.FEED)) {
            val b = WidgetSizing.breakpoints(k)
            assertEquals(b.sorted(), b)
            assertEquals(b.size, b.map { WidgetSizing.rows(k, it.toFloat()) }.toSet().size)
        }
    }
}
