"""Chinese statutory days under the schedule in force from 2025.
The provider specifies Monday–Friday, excluding statutory holidays. A Saturday
worked in lieu of a weekday does not turn into a Monday. All times are Beijing.
"""

from datetime import date, timedelta
from functools import lru_cache
from math import radians, sin

# Lunar 1/1, 5/5 and 8/15 converted by ChineseLunisolarCalendar (skip leap month).
# One row per five years beginning in 2025. MMDD repeated three times per year.
LUNAR = """012905311006 021706190925 020606090915 012605281003 021306160922
020306050912 012306241001 021106120919 013106010908 021906200927
020806100916 012805301004 021506180924 020406070913 012405271002
021206140920 020106030910 012206220928 021006110917 013005311005
021706190925 020606080915 012605291004 021406150922 020206040911
012306230930 021106130919 020106010907 021906200926 020806100916
012805301005 021506170924 020406060913 012406251002 021206140921
020206030909 012106220928 020906110917 012906011006 021706190925
020506080915 012605281003 021406160923 020306040911 012306230929
021106130919 013106020908 021906200926 020706100916 012705301005
021506170924 020506060912 012406241001 021206140920 020206040910
012206220928 020906110917 012906011006 021706190926 020606070914
012605271003 021406150922 020306050911 012406230929 021006130918
013006020908 021806210927 020706090916 012705291005 021506170924
020506060913 012506240930 021206140920 020106040909 012106230929""".split()


def qingming(year):
    # Apparent solar longitude 15 degrees, evaluated at midnight UTC+8.
    for day in range(3, 7):
        d = date(year, 4, day)
        t = ((d - date(2000, 1, 1)).days - 0.5 - 8 / 24) / 36525
        mean = 280.46646 + t * (36000.76983 + 0.0003032 * t)
        m = radians(357.52911 + t * (35999.05029 - 0.0001537 * t))
        center = (
            (1.914602 - t * (0.004817 + 0.000014 * t)) * sin(m)
            + (0.019993 - 0.000101 * t) * sin(2 * m)
            + 0.000289 * sin(3 * m)
        )
        angle = (mean + center - 0.00569 - 0.00478 * sin(radians(125.04 - 1934.136 * t))) % 360
        if angle >= 15:
            return d - timedelta(days=1)
    raise ValueError("清明节日期超出预期")


@lru_cache(maxsize=80)
def holidays(y):
    result = {date(y, 1, 1): "元旦", qingming(y): "清明节", date(y, 5, 1): "劳动节", date(y, 5, 2): "劳动节"}
    result.update({date(y, 10, i): "国庆节" for i in (1, 2, 3)})
    if 2025 <= y <= 2099:
        code = LUNAR[y - 2025]
        spring, dragon, moon = (date(y, int(code[i : i + 2]), int(code[i + 2 : i + 4])) for i in (0, 4, 8))
        result.update({spring + timedelta(days=i): "春节" for i in (-1, 0, 1, 2)})
        result[dragon] = "端午节"
        result[moon] = "中秋节"
    return result
