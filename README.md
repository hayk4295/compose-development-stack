# Compose Development Stack

This lab rehearses how three development services start: a synthetic store,
a worker, and a web endpoint. The worker waits for a healthy store. The web
service waits for a healthy store and a *started* worker, not necessarily a
healthy worker. Only web has a host port.

## Run the plan without Docker

Python 3.10+; no dependencies or network calls:

```sh
python -B plan.py compose.example.json
python -B -m unittest -v
```

The report puts `store`, `worker`, and `web` in three startup layers,
then shows their exact conditions and the loopback-only web binding at
`127.0.0.1:18082`. It rejects missing dependencies, cycles, health-gated
services with no declared check, bindings that aren't loopback, port
collisions, and unsupported lab settings. Exit codes: 0 valid plan; 2 malformed
or unsupported stack. Layers mean precedence, not timing or actual health.

**Practice:** Make a copy of the JSON, remove the store's healthcheck,
then run the planner on your copy. It should reject the stack. Restore
the healthcheck and change the worker condition under web to
`service_healthy`. Explain why the layer order stays the same but the
condition changes. Don't confuse a readiness check with application
connectivity: the sample HTTP handler doesn't actually query a store.

## Optional Compose run

Use only the trusted example as provided, on your own development machine.
It requires an existing local image tagged `python:3.12-alpine` and Docker
Compose v2. The stack sets `pull_policy: never`; the rehearsal need not pull
an image. Skip this section if the image or runtime isn't already available.

```sh
docker image inspect python:3.12-alpine
docker compose -p compose82-lab -f compose.example.json config
docker compose -p compose82-lab -f compose.example.json up -d --pull never
docker compose -p compose82-lab -f compose.example.json ps
curl --noproxy '*' http://127.0.0.1:18082/health
docker compose -p compose82-lab -f compose.example.json down
```

Use the final `down` only for this rehearsal project. Docker wasn't available
during development; the Compose config/run and its multi-container behavior
were not verified. The Python planner and single-service HTTP health response
were tested; the HTTP smoke test uses local loopback on a dynamically assigned
port. This isn't a general-purpose Compose parser, a security scanner, or a
sandbox for arbitrary Compose files. It only recognizes this lab's small JSON
subset, and doesn't execute the health-check declarations or inspect host
port usage.
