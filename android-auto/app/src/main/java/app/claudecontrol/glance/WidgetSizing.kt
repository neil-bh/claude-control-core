package app.claudecontrol.glance

/**
 * Which size-specific variant of a widget to draw (Android 12+ hands the launcher one drawing per size and it picks
 * the one that fits). Pure arithmetic, so it is unit tested. The default (the tallest step) is exactly today's look;
 * shorter widgets only show fewer rows, never different content.
 */
object WidgetSizing {
    /** Height steps as (from dp, rows), shortest first: a widget at least that tall shows that many rows. */
    private val needs = listOf(0 to 1, 90 to 2, 130 to 3)
    private val sessions = listOf(0 to 2, 120 to 3, 170 to 4, 215 to 5)
    private val feed = listOf(0 to 1, 90 to 2, 130 to 3)

    private fun steps(kind: GlanceKind): List<Pair<Int, Int>>? = when (kind) {
        GlanceKind.NEEDS -> needs
        GlanceKind.SESSIONS -> sessions
        GlanceKind.FEED -> feed
        else -> null // reply, strip and server have one layout: nothing to trim
    }

    /** The most rows the kind ever shows (today's count); 0 for kinds with a single layout. */
    fun maxRows(kind: GlanceKind): Int = steps(kind)?.last()?.second ?: 0

    /** How many rows a widget [heightDp] tall shows; 0 for kinds with a single layout. */
    fun rows(kind: GlanceKind, heightDp: Float): Int {
        val s = steps(kind) ?: return 0
        return s.lastOrNull { heightDp >= it.first }?.second ?: s.first().second
    }

    /** The heights to supply a drawing for (the lower edge of each step), shortest first. Empty: one drawing is enough. */
    fun breakpoints(kind: GlanceKind): List<Int> = steps(kind)?.map { it.first }.orEmpty()
}
