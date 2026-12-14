"""Docker TestBed historian: independent acquisition, catalog and durable DB transactions.
Bounded volatile FIFO, no PLC writes, same historian schema and credentials.
On full queue drop newest cycle explicitly; retries are idempotent by history PK.
"""
import asyncio
import sys
import site_config as cfg
import math
import os
from pathlib import Path
from datetime import datetime, timezone

import psycopg
from asyncua import Client, ua

PLC_URL = os.environ.get("PLC_URL","opc.tcp://127.0.0.1:4840")
PLC_NAMESPACE = "urn:RockwellAutomation:5069-L330ERM%2FA"
CONTROLLER = "TestBed"
POLL_INTERVAL = 0.5
FLUSH_INTERVAL = 1.0
DISCOVERY_INTERVAL = 60.0
REFRESH_INTERVAL = 10.0
MAX_BROWSE_NODES = 2000
MAX_DEPTH = 20
MAX_ACTIVE_TAGS = 100
READ_BATCH = 32
QUEUE_CYCLES = 1200
MAX_WRITE_CYCLES = 20
RETRY_INTERVAL = 2.0
SHUTDOWN_TIMEOUT = 23.0
STOP = object()

INSERT_HISTORY = """
INSERT INTO tag_history
    (tag_id, collected_at, source_timestamp, value, quality)
VALUES (%s, %s, %s, %s, %s)
ON CONFLICT (tag_id, collected_at) DO NOTHING
"""
UPDATE_CURRENT = """
INSERT INTO tag_current
    (tag_id, collected_at, source_timestamp, value, quality)
VALUES (%s, %s, %s, %s, %s)
ON CONFLICT (tag_id) DO UPDATE SET
    collected_at = EXCLUDED.collected_at,
    source_timestamp = EXCLUDED.source_timestamp,
    value = EXCLUDED.value,
    quality = EXCLUDED.quality
WHERE EXCLUDED.collected_at >= tag_current.collected_at
"""


def log(message):
    print(message, flush=True)


def scalar_value(raw):
    """Return a safe double-precision representation or reject the value."""
    if isinstance(raw, bool):
        return float(raw)
    if isinstance(raw, int) and abs(raw) <= 2**53:
        return float(raw)
    if isinstance(raw, float) and math.isfinite(raw):
        return raw
    return None


async def connect_db(password):
    return await psycopg.AsyncConnection.connect(
        host="database", port=5432, dbname="plc_historian",
        user="plc_collector", password=password, autocommit=True,
        connect_timeout=10, options="-c statement_timeout=15000 -c lock_timeout=10000",
    )


def plc_client(url=None):
    client = Client(url=url or PLC_URL, timeout=10)
    client.session_timeout = 120000
    return client


async def verify_namespace(client):
    namespaces = await client.get_namespace_array()
    if len(namespaces) <= 6 or namespaces[6] != PLC_NAMESPACE:
        raise RuntimeError("PLC namespace changed. Verify tag catalog.")


async def browse_variables(client):
    roots = []
    for node in await client.nodes.objects.get_children():
        if node.nodeid.NamespaceIndex != 6:
            continue
        name = (await node.read_display_name()).Text or ""
        if name.split(",")[-1].strip().lower() == CONTROLLER.lower():
            roots.append(node)
    if len(roots) != 1:
        raise RuntimeError(f"Expected one controller root for {CONTROLLER}; found {len(roots)}")

    stack = [(roots[0], 0)]
    visited = set()
    variables = {}
    while stack:
        node, depth = stack.pop()
        key = node.nodeid.to_string()
        if key in visited:
            continue
        if depth >= MAX_DEPTH or len(visited) >= MAX_BROWSE_NODES:
            raise RuntimeError("Browse limit reached; no new entries registered in this scan")
        visited.add(key)
        for child in await node.get_children_descriptions():
            if child.NodeClass not in (ua.NodeClass.Object, ua.NodeClass.Variable):
                continue
            # Do not follow external-server references.
            if getattr(child.NodeId, "ServerIndex", 0) or getattr(child.NodeId, "NamespaceUri", None):
                continue
            item = client.get_node(child.NodeId)
            ident = item.nodeid.Identifier
            if (child.NodeClass == ua.NodeClass.Variable
                    and item.nodeid.NamespaceIndex == 6 and isinstance(ident, str)):
                variables[item.nodeid.to_string()] = (ident, item)
            stack.append((item, depth + 1))
            if len(stack) + len(visited) > MAX_BROWSE_NODES * 2:
                raise RuntimeError("Browse queue limit reached")
    return variables


async def discover_once(password):
    """Independent session and DB connection; never interrupt the polling task."""
    async with plc_client() as client:
        await verify_namespace(client)
        variables = await browse_variables(client)
        async with await connect_db(password) as db:
            rows = await (await db.execute("SELECT tag_name, node_id, enabled FROM tags")).fetchall()
            names = {r[0].casefold() for r in rows}
            ids = {r[1] for r in rows}
            available = max(0, MAX_ACTIVE_TAGS - sum(bool(r[2]) for r in rows))
            candidates = [(key, name, node) for key, (name, node) in sorted(variables.items())
                          if key not in ids and name.casefold() not in names]
            registered = 0
            skipped = 0
            for start in range(0, len(candidates), READ_BATCH):
                if available == 0:
                    break
                batch = candidates[start:start + READ_BATCH]
                values = await client.read_attributes([x[2] for x in batch], ua.AttributeIds.Value)
                if len(values) != len(batch):
                    raise RuntimeError("Unexpected discovery read response length")
                for (key, name, _), data in zip(batch, values):
                    if available == 0:
                        break
                    if name.casefold() in names:
                        continue
                    raw = data.Value.Value if data.StatusCode.is_good() and data.Value is not None else None
                    if scalar_value(raw) is None:
                        skipped += 1
                        continue
                    desc = ("OPC UA Boolean; historian stores FALSE=0, TRUE=1."
                            if isinstance(raw, bool) else "Automatically discovered numeric scalar.")
                    cur = await db.execute("""
                        INSERT INTO tags (tag_name, node_id, description)
                        VALUES (%s, %s, %s) ON CONFLICT DO NOTHING
                    """, (name, key, desc))
                    if cur.rowcount == 1:
                        registered += 1
                        available -= 1
                        names.add(name.casefold())
                        log(f"[DISCOVERY] Registered {name} ({key})")
            log(f"[DISCOVERY] Found {len(variables)} variable nodes; new scalar tags: {registered}; "
                f"unsupported or unreadable new nodes skipped: {skipped}; remaining automatic slots: {available}")


async def discovery_loop(password):
    while True:
        try:
            await asyncio.wait_for(discover_once(password), timeout=45)
        except Exception as exc:
            log(f"[DISCOVERY] Scan failed; existing catalog preserved: {type(exc).__name__}: {exc}")
        await asyncio.sleep(DISCOVERY_INTERVAL)


async def load_tags(db):
    cur = await db.execute("SELECT tag_id, tag_name, node_id FROM tags WHERE enabled ORDER BY tag_id")
    return await cur.fetchall()


async def flush_data(db, buffer):
    if not buffer:
        return 0
    latest = {row[0]: row for row in buffer}
    async with db.transaction():
        async with db.cursor() as cur:
            await cur.executemany(INSERT_HISTORY, buffer)
            await cur.executemany(UPDATE_CURRENT, list(latest.values()))
    count = len(buffer)
    buffer.clear()
    return count


class State:
    def __init__(self):
        self.tags = ()
        self.catalog_ready = asyncio.Event()
        self.acquired = self.saved = self.missed = self.dropped = 0
        self.dropped_rows = self.retries = self.inflight_rows = 0
        self.highwater = 0


async def catalog_loop(password, state):
    while True:
        try:
            async with await connect_db(password) as db:
                while True:
                    updated = tuple(await load_tags(db))
                    if updated != state.tags or not state.catalog_ready.is_set():
                        state.tags = updated
                        state.catalog_ready.set()
                        log(f"[CATALOG] Active tags: {len(updated)}")
                    await asyncio.sleep(REFRESH_INTERVAL)
        except Exception as exc:
            log(f"[CATALOG] Refresh failed; retaining last catalog: {type(exc).__name__}: {exc}")
            await asyncio.sleep(RETRY_INTERVAL)


class CycleQueue(asyncio.Queue):
    def full(self):
        return self.qsize() >= QUEUE_CYCLES


def install(c):
    global PLC_URL, POLL_INTERVAL, FLUSH_INTERVAL, DISCOVERY_INTERVAL, REFRESH_INTERVAL
    global MAX_ACTIVE_TAGS, READ_BATCH, QUEUE_CYCLES, MAX_WRITE_CYCLES, RETRY_INTERVAL
    PLC_URL='opc.tcp://'+cfg.authority(c)
    POLL_INTERVAL=c['poll']/1000
    FLUSH_INTERVAL=c['flush']
    DISCOVERY_INTERVAL=c['discovery']
    REFRESH_INTERVAL=c['catalog']
    MAX_ACTIVE_TAGS=c['maxTags']
    READ_BATCH=c['batch']
    QUEUE_CYCLES=c['queue']
    MAX_WRITE_CYCLES=c['write']
    RETRY_INTERVAL=c['retry']


class Manager:
    def __init__(self, base):
        self.base=base
        self.current=cfg.active(base)
        if not (cfg.ROOT/'active.json').exists():
            cfg.write('active.json',self.current)
        install(self.current['config'])

    def request(self,queue,state):
        req=cfg.pending(self.current)
        if req:
            try:
                c=cfg.validate(req['config'],self.base)
                if queue.qsize()>c['queue'] or len(state.tags)>c['maxTags']:
                    raise cfg.Invalid('Queue occupancy or active tag count exceeds proposed limit.')
            except cfg.Invalid as exc:
                self.reject(req,str(exc))
                return None
        return req

    def reject(self,req,reason):
        cfg.write('rejected.json',dict(id=req['id'],reason=reason))

    def accept(self,req):
        self.current=cfg.commit(self.current,req)
        install(self.current['config'])
        log(f"[CONFIG] Activated revision {self.current['version']}")


async def acquire(queue, state, manager=None):
    await state.catalog_ready.wait()
    loop = asyncio.get_running_loop()
    unsupported_logged = set()
    while True:
        req=None
        try:
            req=manager.request(queue,state) if manager else None
            url='opc.tcp://'+cfg.authority(req['config']) if req else PLC_URL
            async with plc_client(url) as client:
                await verify_namespace(client)
                if manager:
                    await cfg.check_identity(client,manager.base)
                log("[ACQUIRE] Connected to configured controller")
                next_poll = loop.time()
                timing = []
                tags = None
                nodes = []
                while True:
                    if manager:
                        req=manager.request(queue,state)
                        target='opc.tcp://'+cfg.authority(req['config']) if req else PLC_URL
                        if target!=url:
                            break
                    start = loop.time()
                    wake = max(0.0, (start-next_poll)*1000)
                    if state.tags != tags:
                        tags = state.tags
                        nodes = [client.get_node(t[2]) for t in tags]
                    rows = []
                    read_ms = 0.0
                    for offset in range(0, len(nodes), READ_BATCH):
                        batch = nodes[offset:offset+READ_BATCH]
                        begin = loop.time()
                        values = await client.read_attributes(batch, ua.AttributeIds.Value)
                        read_ms += (loop.time()-begin)*1000
                        collected_at = datetime.now(timezone.utc)
                        if len(values) != len(batch):
                            raise RuntimeError("Unexpected OPC UA response length")
                        for tag, data in zip(tags[offset:offset+READ_BATCH], values):
                            quality = data.StatusCode.name
                            value = None
                            if data.StatusCode.is_good() and data.Value is not None:
                                value = scalar_value(data.Value.Value)
                                if value is None:
                                    quality = "CollectorUnsupportedValue"
                                    if tag[0] not in unsupported_logged:
                                        log(f"[ACQUIRE] Unsupported value for {tag[1]}")
                                        unsupported_logged.add(tag[0])
                            rows.append((tag[0], collected_at, data.SourceTimestamp, value, quality))
                    if req:
                        if not rows or len(rows)!=len(state.tags) or any(r[-1]!='Good' for r in rows):
                            manager.reject(req,'A complete Good-quality read is required.')
                            break
                        manager.accept(req)
                        req=None
                    if rows:
                        state.acquired += len(rows)
                        try:
                            queue.put_nowait(rows)
                            state.highwater = max(state.highwater, queue.qsize())
                        except asyncio.QueueFull:
                            state.dropped += 1
                            state.dropped_rows += len(rows)
                            if state.dropped == 1 or state.dropped % 20 == 0:
                                log(f"[LOSS] Queue full; dropped newest cycle; dropped_cycles={state.dropped} dropped_rows={state.dropped_rows}")
                    next_poll += POLL_INTERVAL
                    now = loop.time()
                    skipped = max(0, math.ceil((now-next_poll)/POLL_INTERVAL))
                    if skipped:
                        next_poll += skipped*POLL_INTERVAL
                        state.missed += skipped
                    timing.append((read_ms, wake, skipped))
                    if skipped:
                        log(f"[ACQUIRE] slow cycle read_ms={read_ms:.1f} wake_ms={wake:.1f} skipped={skipped}")
                    if len(timing) >= 20:
                        log(f"[ACQUIRE] cycles={len(timing)} read_avg_ms={sum(t[0] for t in timing)/len(timing):.1f} "
                            f"read_max_ms={max(t[0] for t in timing):.1f} wake_max_ms={max(t[1] for t in timing):.1f} "
                            f"skipped={sum(t[2] for t in timing)} missed_total={state.missed} "
                            f"queue={queue.qsize()}/{QUEUE_CYCLES} highwater={state.highwater} "
                            f"acquired={state.acquired} saved={state.saved} inflight_rows={state.inflight_rows} "
                            f"dropped_cycles={state.dropped} dropped_rows={state.dropped_rows} retries={state.retries}")
                        timing.clear()
                    await asyncio.sleep(max(0, next_poll-loop.time()))
        except Exception as exc:
            if req:
                try:
                    manager.reject(req,'Collector could not verify or commit proposed settings.')
                except OSError:
                    log('[CONFIG] Cannot write rejection status')
            log(f"[ACQUIRE] PLC session failed; reconnecting: {type(exc).__name__}: {exc}")
            await asyncio.sleep(RETRY_INTERVAL)


async def writer(password, queue, state):
    db = None
    loop = asyncio.get_running_loop()
    try:
        while True:
            first = await queue.get()
            if first is STOP:
                queue.task_done()
                return
            rows = list(first)
            cycles = 1
            deadline = loop.time() + FLUSH_INTERVAL
            stopping = False
            state.inflight_rows = len(rows)
            while cycles < MAX_WRITE_CYCLES:
                try:
                    item = queue.get_nowait()
                except asyncio.QueueEmpty:
                    remaining = deadline-loop.time()
                    if remaining <= 0:
                        break
                    try:
                        item = await asyncio.wait_for(queue.get(), remaining)
                    except asyncio.TimeoutError:
                        break
                if item is STOP:
                    stopping = True
                    break
                rows.extend(item)
                cycles += 1
                state.inflight_rows = len(rows)
            while True:
                try:
                    if db is None or db.closed:
                        db = await connect_db(password)
                        log("[WRITER] Connected to PostgreSQL")
                    begin = loop.time()
                    # flush_data clears its input after successful commit only.
                    count = await flush_data(db, rows)
                    duration = (loop.time()-begin)*1000
                    state.saved += count
                    state.inflight_rows = 0
                    for _ in range(cycles):
                        queue.task_done()
                    log(f"[WRITER] Saved={count} Total={state.saved} flush_ms={duration:.1f} "
                        f"cycles={cycles} queue={queue.qsize()}/{QUEUE_CYCLES} retries={state.retries}")
                    break
                except Exception as exc:
                    state.retries += 1
                    log(f"[WRITER] Retry same batch of {len(rows)} rows; queue={queue.qsize()}: {type(exc).__name__}: {exc}")
                    if db is not None:
                        try:
                            await db.close()
                        except Exception:
                            pass
                        db = None
                    await asyncio.sleep(RETRY_INTERVAL)
            if stopping:
                queue.task_done()
                return
    finally:
        if db is not None:
            await db.close()


async def main():
    password = Path("/run/secrets/plc_collector").read_text(encoding="utf-8").strip()
    if not password:
        raise RuntimeError("Collector password file is empty")
    manager=Manager(cfg.defaults(sys.modules[__name__])) if cfg.ROOT else None
    queue = CycleQueue(maxsize=QUEUE_CYCLES)
    state = State()
    workers = [asyncio.create_task(catalog_loop(password,state)),
               asyncio.create_task(discovery_loop(password)),
               asyncio.create_task(acquire(queue,state,manager))]
    storage = asyncio.create_task(writer(password,queue,state))
    log(f"[START] Async collector; {POLL_INTERVAL*1000:g} ms polling; bounded volatile queue; independent DB writer")
    try:
        done, _ = await asyncio.wait([*workers,storage], return_when=asyncio.FIRST_COMPLETED)
        for task in done:
            task.result()
        raise RuntimeError("Collector task exited unexpectedly")
    finally:
        for task in workers:
            task.cancel()
        await asyncio.gather(*workers, return_exceptions=True)
        async def drain():
            await queue.put(STOP)
            await storage
        if not storage.done():
            try:
                await asyncio.wait_for(drain(), timeout=SHUTDOWN_TIMEOUT)
            except asyncio.TimeoutError:
                log("[LOSS] Shutdown drain timed out; uncommitted volatile samples may be lost")
        if not storage.done():
            storage.cancel()
        await asyncio.gather(storage, return_exceptions=True)
        log(f"[STOP] acquired={state.acquired} saved={state.saved} dropped_rows={state.dropped_rows} "
            f"unconfirmed_rows={max(0,state.acquired-state.saved-state.dropped_rows)}")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
