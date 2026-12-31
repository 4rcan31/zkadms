# zkadms

The protocol ZKTeco attendance clocks speak to a server (ADMS, also called PUSH), in Python, and nothing else.

A clock always calls first, over HTTP: to say hello, to send punches, to ask whether there is something to do. This
library reads those requests and writes the answers. It opens no port, stores nothing and does not decide which clocks
are welcome. That is up to the program that uses it. It needs Python 3.10 and no other package.

**Tried in part with a real clock**, a MB360: it says hello, sends punches, answers `ask_info`, and with `check` sends
everybody it has, with fingerprints and faces. The rest follows [a document of the protocol][doc] and what other servers
do, and is tested against a clock made of code. Another project [put a fingerprint in a real clock and asked for it
back][vz] with the commands `set_fingerprint` and `ask_fingerprints` write. We know of no published try of
`enroll_fingerprint`.

## Use

```python
from flask import Flask, request
import zkadms

app = Flask(__name__)
welcome = {"DEMO1"}
punches = {}
orders = {1: zkadms.set_user("1001", "Ana")}


@app.route("/iclock/<path:_>", methods=["GET", "POST"])
def clocks(_):
    try:
        said = zkadms.read(request.method, request.path, request.args, request.get_data())
    except zkadms.NotUnderstood:
        return "", 404
    reply = zkadms.refused(403) if said.serial not in welcome else answer(said)
    return reply.body, reply.status, {"Content-Type": "text/plain"}


def answer(said):
    match said:
        case zkadms.Hello():
            return zkadms.settings(said.serial, zkadms.Settings(time_zone=-6))
        case zkadms.Punches():
            for punch in said.items:
                punches[said.serial, punch.person, punch.at] = punch  # save it first
            return zkadms.accepted(len(said.items))                   # then say yes
        case zkadms.Poll():
            return zkadms.commands(orders.items())
        case zkadms.Results():
            for result in said.items:
                orders.pop(result.id, None)
    return zkadms.accepted()
```

Three rules that keep the data right:

- **Say `accepted` only when the data is saved.** Until then the clock keeps it and sends it again. With `refused`, or
  no answer, nothing is lost.
- **The same punch can arrive twice**, if a yes got lost. The serial number, the person and the time tell it is the
  same.
- **Look at `unread`.** Lines that could not be read are there, as they came.

And one about trust: **a serial number is not a password.** The clock says it in every request and anybody can copy it.
Do not open `/iclock/` to the internet with nothing else in front.

## What it reads

| Class | The clock | Answer |
|---|---|---|
| `Hello` | started, and asks how to behave | `settings` |
| `Punches` | sends who came and when | `accepted` |
| `Poll` | asks whether there is something to do | `commands` |
| `Results` | says how each command ended | `accepted` |
| `Changes` | sends people, fingerprints and faces enrolled at it | `accepted` |
| `Info`, `Ping` | tells about itself, or that it is there | `accepted` |
| `Unknown` | sends something not read here, such as photos | `accepted`, or it will insist |

`set_user`, `delete_user`, `set_fingerprint`, `set_face`, `ask_fingerprints`, `enroll_fingerprint`, `ask_punches`,
`ask_info` and `check` write the usual commands. `commands` takes any other as text.

To let a person use a second clock, get the fingerprints and the face from the first one, and put them in the other after
the person. Both clocks have to use the same version of the algorithm (`ZKFPVersion` and `ZKFaceVersion` in `Info`).
A clock sends everybody again when it gets `check` and then hears, in the answer to its `Hello`, `change_stamp="0"`.
With `punch_stamp=zkadms.SENT` in that same answer it leaves out the punches, which can be many.

## What does not belong here

If the manual of the clock would say it, it belongs here. If it takes knowing who an employee is, which site a clock is
at, or where the data is kept, it does not.

## Try it

```
python -m unittest discover -s tests
python tests/clock.py http://127.0.0.1:5000 --serial DEMO1 --punch 1001
```

## License

MIT, in [LICENSE](LICENSE): use it, change it and sell it, keeping the notice. It comes with no warranty, and whoever runs
it answers for that use.

[vz]: https://github.com/vzeturn/adms-collector
[doc]: http://f02.s.alicdn.com/kf/HTB1PANmFVXXXXaCXVXX.PRXFXXXk.pdf
