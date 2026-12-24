"""Render the seasonal clock offscreen with mock rooms and no bridge."""
import tempfile
from pathlib import Path
import check_cottage as cottage

if __name__=="__main__":
    cottage.PROBE=cottage.PROBE.split('    if "--explore"')[0]+"""
    m._next_clock_poll=Time.get_ticks_msec()+60000
    m.desktop_mode.set_mode(0)
    m._sync_desktop_toolbar()
    var stamp={"year":2026,"month":12,"day":25,"weekday":5,"hour":16,"minute":55}
    m._refresh_clock(stamp)
    m.objects.Outside.sync(m,m.objects._state,m.objects.fixtures())
    var c=m.home_clock
    assert(c.visible and c.sky.holiday=="圣诞节" and c.period=="golden")
    assert(not c.ambience.playing)
    await shot("day")
    stamp.hour=22
    m._refresh_clock(stamp)
    assert(c.period=="night" and house.shell._night)
    await shot("night")
    assert(before==m.character.global_position and not c.ambience.enabled)
    print("COTTAGE_OK")
    quit()
"""
    with tempfile.TemporaryDirectory() as tmp:
        cottage.run(Path(tmp),None,False)
