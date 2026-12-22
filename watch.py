"""Watch Spring Mountain's Track Hero calendar for open seats in the
2-Day Cadillac V-Performance Academy and alert via ntfy (push + email)."""
import json, os, time, urllib.request, urllib.parse, datetime

FEED = "https://api.trackhero.com/api/guest/events/feed/16/"
BOOK = "https://racespringmountain.trackhero.com/racespringmountain/book-reservation?"
STATE = "state.json"
TOPIC = os.environ.get("NTFY_TOPIC") or "blackwing-seats-6377f6519290"
EMAIL = ""
ALERTED = []
LOOP_SECONDS = int(os.environ.get("LOOP_SECONDS", "270"))
INTERVAL = 45

def fetch():
    today = datetime.date.today()
    q = urllib.parse.urlencode({"start": (today - datetime.timedelta(days=1)).isoformat(),
                                "end": f"{today.year + 2}-12-31",
                                "categories": "[272]", "venues": "", "name": ""})
    req = urllib.request.Request(FEED + "?" + q, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=30) as r:
        data = json.load(r)
    return [e for e in data["data"]["result"]
            if "Cadillac V-Performance Academy" in e.get("title", "") and not e.get("is_cancel")]

def seats(e):
    return (e.get("max_people") or 0) - (e.get("filled_count") or 0) - (e.get("hold_capacity") or 0)

def link(e):
    return BOOK + urllib.parse.urlencode({"slot_id": e["data_shift_id"], "event_id": e["id"], "team_id": 16})

def open_issue(title, body, url):
    """Backup email: GitHub emails the owner when the bot assigns and @mentions him in an issue.
    (Failed-run emails go only to whoever started the run, and the bot starts its own runs.)"""
    repo, token = os.environ.get("GITHUB_REPOSITORY"), os.environ.get("GH_TOKEN")
    if not (repo and token):
        raise RuntimeError("no GitHub token for backup email")
    owner = repo.split("/")[0]
    data = json.dumps({"title": title, "assignees": [owner],
                       "body": f"@{owner} {body}\n\n[Book now]({url})"}).encode()
    req = urllib.request.Request(f"https://api.github.com/repos/{repo}/issues", data=data,
                                 headers={"Authorization": f"Bearer {token}",
                                          "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        print("BACKUP EMAIL ISSUE:", json.load(resp)["html_url"])

def notify(title, body, url, priority="urgent"):
    """Send push and backup email independently; raise (so it is retried) only if both fail."""
    sent = 0
    for send in (lambda: push(title, body, url, priority), lambda: open_issue(title, body, url)):
        try:
            send(); sent += 1
        except Exception as ex:
            print("alert channel failed:", ex)
    if not sent:
        raise RuntimeError("no alert channel worked for: " + title)
    print("ALERT:", title)
    ALERTED.append(title)

def push(title, body, url, priority):
    headers = {"Title": title, "Priority": priority, "Tags": "racing_car", "Click": url,
               "Actions": f"view, Book now, {url}"}
    if EMAIL:
        headers["Email"] = EMAIL
    req = urllib.request.Request(f"https://ntfy.sh/{TOPIC}", data=body.encode(), headers=headers)
    urllib.request.urlopen(req, timeout=30).read()
    print("PUSH SENT:", title)

def load():
    try:
        return json.load(open(STATE))
    except Exception:
        return {"open": [], "known": []}

def check(state):
    events = fetch()
    known = set(state["known"]); was_open = set(state["open"]); now_open = set()
    first_run = not known
    for e in events:
        key = str(e["id"]); day = datetime.date.fromisoformat(e["data-date"]).strftime("%a %b %d, %Y")
        n = seats(e)
        if n > 0 and e.get("registration_open"):
            now_open.add(key)
            if key not in was_open:
                notify(f"SEAT OPEN: Cadillac Academy {day}",
                       f"{n} seat(s) open for the 2-Day Cadillac V-Performance Academy starting {day}. "
                       f"Book now or call Darci Bolen (775) 727-6363.", link(e))
        if key not in known and not first_run:
            notify(f"New class added: {day}",
                   f"New Cadillac Academy class starting {day}: {e['filled_count']}/{e['max_people']} booked.",
                   link(e), priority="high")
        known.add(key)
    state["open"] = sorted(now_open); state["known"] = sorted(known)
    state["checked"] = datetime.datetime.utcnow().isoformat(timespec="seconds") + "Z"
    print(state["checked"], " ".join(f"{e['data-date']}:{e['filled_count']}/{e['max_people']}" for e in events))

def main():
    state = load(); end = time.time() + LOOP_SECONDS
    while True:
        try:
            check(state)
        except Exception as ex:
            print("check failed:", ex)
        json.dump(state, open(STATE, "w"), indent=1)
        if time.time() + INTERVAL > end:
            break
        time.sleep(INTERVAL)

if __name__ == "__main__":
    if os.environ.get("TEST_ALERT"):
        notify("Test: Cadillac seat watcher is working",
               "This is a test. You'll get an alert like this when a seat opens.",
               "https://www.springmountainmotorsports.com/driving-schools/cadillac-v-performance-academy/cadillac-calendar/",
               priority="high")
    else:
        main()
    if ALERTED and not os.environ.get("TEST_ALERT"):
        # Mark the run as failed so seat alerts stand out in the run list.
        raise SystemExit("SEAT ALERT: " + " | ".join(ALERTED))
