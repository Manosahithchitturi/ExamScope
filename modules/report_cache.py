
import json
import secrets
import time

from collections import OrderedDict
from threading import Lock


REPORT_TTL = 45 * 60

MAX_REPORTS = 12

MAX_REPORT_BYTES = 8 * 1024 * 1024

MAX_CACHE_BYTES = 32 * 1024 * 1024


_CACHE = OrderedDict()

_LOCK = Lock()


REPORT_FIELDS = (

    "summary",

    "syllabus_analysis",

    "repeat_analysis",

    "validation",

    "warnings",

    "results",

    "syllabus_name",

    "syllabus_pages",

    "syllabus_extraction",

    "subject_name",

    "preparation_priorities"

)


def purge_expired(now):

    expired = [

        token

        for token, (expiry, payload) in _CACHE.items()

        if expiry <= now

    ]

    for token in expired:

        _CACHE.pop(token, None)


def register_report(context):

    report_data = {

        field: context.get(field)

        for field in REPORT_FIELDS

    }

    payload = json.dumps(

        report_data,

        ensure_ascii=False

    ).encode("utf-8")

    if len(payload) > MAX_REPORT_BYTES:

        return None

    token = secrets.token_urlsafe(32)

    now = time.monotonic()

    with _LOCK:

        purge_expired(now)

        while _CACHE and (

            len(_CACHE) >= MAX_REPORTS

            or sum(

                len(item[1])

                for item in _CACHE.values()

            ) + len(payload) > MAX_CACHE_BYTES

        ):

            _CACHE.popitem(last=False)

        _CACHE[token] = (

            now + REPORT_TTL,

            payload

        )

    return token


def get_report(token):

    if not isinstance(token, str):

        return None

    if len(token) != 43:

        return None

    with _LOCK:

        purge_expired(time.monotonic())

        entry = _CACHE.get(token)

        if entry is None:

            return None

        _CACHE.move_to_end(token)

        payload = entry[1]

    return json.loads(

        payload.decode("utf-8")

    )
