// Generated from the permanent hash-only takedown registry at deployment.
const TAKEDOWN_HASHES = new Set(["271b8e25de1622ce9b9efd2e14f71a5d7bb4b23e83446deea5005e4983ea0999"]);
async function isTakenDown(id){
  if(typeof id!=="string")return false;
  const bytes=await crypto.subtle.digest("SHA-256",new TextEncoder().encode(id.trim().toLowerCase()));
  return TAKEDOWN_HASHES.has(Array.from(new Uint8Array(bytes),b=>b.toString(16).padStart(2,"0")).join(""));
}
const MAX_UPLOAD_BYTES = 64 * 1024 * 1024;
const ARCHIVE_FIELD_BATCH_MAX = 250;

// Public submissions are parsed/sanitized inside the Worker, so keep their
// compressed/raw limits lower than the trusted private direct-import route.
const MAX_PUBLIC_UPLOAD_BYTES = 16 * 1024 * 1024;
const MAX_PUBLIC_DECOMPRESSED_BYTES = 64 * 1024 * 1024;
const MAX_PUBLIC_BOTS = 5000;
const MAX_PUBLIC_BOT_BYTES = 2 * 1024 * 1024;
const PUBLIC_SUBMISSIONS_PER_24H = 6;
const PUBLIC_SUBMISSION_GROUP_MAX_CHUNKS = 12;
const REJECTED_PAYLOAD_RETENTION_MS = 7 * 24 * 60 * 60 * 1000;

const QUEUE_PREFIX = "_imports/bot-status/queued";
const SUB_PENDING_PREFIX = "_submissions/bot-status/pending";
const SUB_PENDING_META_PREFIX = "_submissions/bot-status/meta/pending";
const SUB_ANALYSIS_PREFIX = "_submissions/bot-status/analysis";
const SUB_APPROVED_PREFIX = "_submissions/bot-status/reviewed/approved";
const SUB_REJECTED_PREFIX = "_submissions/bot-status/reviewed/rejected";
const SUB_REJECTED_PAYLOAD_PREFIX = "_submissions/bot-status/rejected-payload";
const SUB_RATE_PREFIX = "_submissions/bot-status/rate";

const PUBLIC_IMPORT_FIELDS = new Set([
  "character_id", "characterId", "id", "uuid",
  "name", "title", "description", "greeting", "greetings",
  "alternate_greetings", "personality", "scenario",
  "example_dialogue", "example_dialogues", "definition", "persona",
  "character_definition", "characterDefinition", "system_prompt",
  "post_history_instructions",
  "creator_username", "creator", "language", "type", "visibility", "tags",
  "avatar_url", "avatar", "image", "avatar_is_nsfw", "is_nsfw",
  "definition_visible", "definition_size_category", "token_count",
  "has_lorebooks", "lorebooks", "group_size_category", "group_addable",
  "createdAt", "updatedAt",
  "num_messages", "num_messages_24h", "rating_score", "rating_count",
]);

function corsHeaders() {
  return {
    "Access-Control-Allow-Origin": "*",
    "Access-Control-Allow-Methods": "POST, OPTIONS, GET",
    "Access-Control-Allow-Headers":
      "Authorization, Content-Type, Content-Encoding, X-Import-Filename, X-Exported-At, X-Install-Id, X-Submission-Group, If-None-Match",
    "Access-Control-Expose-Headers":"ETag, Retry-After",
    "Access-Control-Max-Age": "86400",
  };
}

function json(data, status = 200) {
  return new Response(JSON.stringify(data), {
    status,
    headers: {
      "Content-Type": "application/json; charset=utf-8",
      "Cache-Control": "no-store",
      ...corsHeaders(),
    },
  });
}

function archiveMeaningful(value) {
  if (value == null) return false;
  if (typeof value === "string") return value.trim() !== "";
  if (Array.isArray(value)) return value.some(archiveMeaningful);
  if (typeof value === "object") return Object.values(value).some(archiveMeaningful);
  return true;
}

function archiveBestField(record, keys) {
  if (record?.importPrivacyVersion!==2&&(record?.current?.["qol-bot-status-import"]||record?.imports?.qolBotStatus)) return archivePublicField(record,keys);
  const lastKnown = record?.lastKnown && typeof record.lastKnown === "object" ? record.lastKnown : {};
  for (const key of keys) if (archiveMeaningful(lastKnown[key])) return lastKnown[key];
  const current = record?.current && typeof record.current === "object" ? record.current : {};
  for (const source of Object.values(current)) {
    if (!source || typeof source !== "object" || Array.isArray(source)) continue;
    for (const key of keys) if (archiveMeaningful(source[key])) return source[key];
  }
  return null;
}

function archiveFieldFlags(record) {
  return {
    personality: archiveMeaningful(archiveBestField(record, ["persona", "personality", "definition", "character_definition", "characterDefinition"])),
    scenario: archiveMeaningful(archiveBestField(record, ["scenario"])),
    dialogue: archiveMeaningful(archiveBestField(record, ["dialogue", "example_dialogue", "example_dialogues"])),
  };
}

function validArchiveBotId(value) {
  const id = String(value || "").trim().toLowerCase();
  return /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/.test(id) ? id : "";
}

async function readArchiveJson(bucket, key) {
  const object = await bucket.get(key);
  if (!object) return null;
  try {
    let bytes = new Uint8Array(await object.arrayBuffer());
    if (bytes.length >= 2 && bytes[0] === 0x1f && bytes[1] === 0x8b) {
      const stream = new Blob([bytes]).stream().pipeThrough(new DecompressionStream("gzip"));
      bytes = new Uint8Array(await new Response(stream).arrayBuffer());
    }
    return JSON.parse(new TextDecoder().decode(bytes));
  } catch {
    return null;
  }
}

function archiveFieldFlagsFromMask(mask) {
  const value = Number(mask || 0);
  return {
    personality: !!(value & 1),
    scenario: !!(value & 2),
    dialogue: !!(value & 4),
  };
}

async function cachedArchiveRichFieldIndex(env) {
  const cache = caches.default;
  const request = new Request("https://archive-field-cache.spicychatarchive.invalid/rich-fields-v1");
  const cached = await cache.match(request);
  if (cached) {
    try { return await cached.json(); } catch {}
  }
  const payload = await readArchiveJson(env.ARCHIVE_BUCKET, "indexes/rich-fields.json");
  const index = payload && payload.complete === true && payload.bots && typeof payload.bots === "object"
    ? payload
    : { schemaVersion: 1, complete: false, bots: {} };
  await cache.put(request, new Response(JSON.stringify(index), {
    headers: { "Content-Type": "application/json; charset=utf-8", "Cache-Control": "public, max-age=300" },
  }));
  return index;
}

async function handleArchiveFieldPresence(request, env) {
  let body;
  try { body = await request.json(); }
  catch { return json({ ok: false, error: "invalid_json" }, 400); }

  const rawIds = Array.isArray(body?.ids) ? body.ids : [];
  const ids = [...new Set(rawIds.map(validArchiveBotId).filter(Boolean))].slice(0, ARCHIVE_FIELD_BATCH_MAX);
  if (!ids.length) return json({ ok: true, fields: {} });

  const index = await cachedArchiveRichFieldIndex(env);
  if (index.complete !== true) return json({ ok: false, error: "rich_field_index_rebuilding" }, 503);

  const fields = {};
  for (const id of ids) if(!(await isTakenDown(id))) fields[id] = archiveFieldFlagsFromMask(index.bots?.[id]);
  return json({ ok: true, fields });
}


// On-demand, text-only snapshot for link-based archive research. One R2 GET
// on a cache miss; no listing, crawl, database writes or background jobs.
// The public endpoint must not disclose unverified QoL-only imports.
const PUBLIC_ARCHIVE_SOURCES = ["character-api", "typesense", "typesense:trending", "typesense:popular", "typesense:top-rated", "typesense:explore"];
function verifiedArchivedPublic(record) {
  const status = String(record?.status?.current || "").toLowerCase();
  if (status !== "public" && status !== "deleted") return false;
  return (Array.isArray(record?.availabilityHistory) ? record.availabilityHistory : []).some(row => {
    const source = String(row?.source || "").toLowerCase();
    return String(row?.status || "").toLowerCase() === "public" &&
      (source === "character-api" || source === "typesense" || source.startsWith("typesense:"));
  });
}
const DEFINITION_FIELDS=new Set(["persona","personality","scenario","definition","character_definition","characterDefinition","dialogue","example_dialogue","example_dialogues"]);
function archivePublicField(record, names) {
  const current = record?.current && typeof record.current === "object" ? record.current : {};
  for (const source of PUBLIC_ARCHIVE_SOURCES) {
    const row = current[source];
    if (!row || typeof row !== "object" || (source==="character-api"?row.visibility!=="public":row.visibility!=null&&row.visibility!=="public")) continue;
    for (const name of names) if ((!DEFINITION_FIELDS.has(name)||row.definition_visible===true)&&archiveMeaningful(row[name])) return row[name];
  }
  // Older public fields may no longer exist in the latest source snapshot.
  // Keep only content from trusted public crawler observations, not QoL imports.
  const history = Array.isArray(record?.fieldHistory) ? record.fieldHistory : [];
  for (let i = history.length - 1; i >= 0; i--) {
    const entry = history[i];
    if (!entry || !PUBLIC_ARCHIVE_SOURCES.includes(String(entry.source || ""))) continue;
    const leaf = String(entry.path || "").split(".").pop();
    if (!names.includes(leaf)) continue;
    if (record?.importPrivacyVersion!==2 && (record?.current?.["qol-bot-status-import"]||record?.imports?.qolBotStatus)) continue;
    if (entry.source==="character-api"||DEFINITION_FIELDS.has(leaf)) continue;
    if (archiveMeaningful(entry.to)) return entry.to;
  }
  return null;
}
function archiveBotText(record, botId) {
  const sections = [
    ["Name", ["name"]],
    ["Title", ["title", "description"]],
    ["Creator", ["creator_username", "creator"]],
    ["Tags", ["tags"]],
    ["Greeting", ["greeting", "greetings"]],
    ["Personality", ["persona", "personality", "definition", "character_definition", "characterDefinition"]],
    ["Scenario", ["scenario"]],
    ["Example Dialogue", ["dialogue", "example_dialogue", "example_dialogues"]],
  ];
  const lines = [
    "SpicyChat Archive — publicly observed bot record",
    "Bot ID: " + botId,
    "Archive page: https://spicychatarchive.drache.uk/bot/?id=" + botId,
    "Original URL: https://spicychat.ai/chatbot/" + botId,
    "Last archive observation: " + String(record.lastSeenAt || "unknown"),
    "Last verified status: " + String(record?.status?.current || "unknown"),
    "Historical snapshot. A saved field does not prove it is still public or current.",
  ];
  for (const [label, names] of sections) {
    const value = archivePublicField(record, names);
    if (!archiveMeaningful(value)) continue;
    const full = Array.isArray(value) ? value.map(String).join(", ") : typeof value === "string" ? value : "";
    if (!full.trim()) continue;
    const max = 20000;
    lines.push("", "## " + label, full.length > max ? full.slice(0, max) + "\n[Truncated; open the Archive page for more.]" : full);
  }
  return lines.join("\n") + "\n";
}
async function handleArchiveBotText(request, env, botId) {
  const id = validArchiveBotId(botId);
  if (!id) return json({ ok: false, error: "invalid_bot_id" }, 400);
  if(await isTakenDown(id)) return new Response(null,{status:410,headers:{'Cache-Control':'no-store'}});
  const cache = globalThis.caches?.default;
  const cacheRequest = new Request(new URL("/api/archive/bot/" + id + ".txt?public-provenance=2", request.url).href);
  if (cache) {
    try { const cached = await cache.match(cacheRequest); if (cached) return cached; } catch {}
  }
  const recordKey = "bots/" + id.replaceAll("-", "").slice(0, 2) + "/" + id + ".json";
  let record;
  try { record = await readArchiveJson(env.ARCHIVE_BUCKET, recordKey); }
  catch { return json({ ok: false, error: "archive_read_unavailable" }, 503); }
  const visible = record && String(record.id || "").toLowerCase() === id && verifiedArchivedPublic(record);
  const response = visible
    ? new Response(archiveBotText(record, id), {
        status: 200,
        headers: {
          "Content-Type": "text/plain; charset=utf-8",
          "Cache-Control": "public, max-age=21600",
          "Content-Disposition": 'inline; filename="spicychat-archive-' + id + '.txt"',
          "X-Robots-Tag": "noindex, nofollow",
          "Access-Control-Allow-Origin": "*",
        }
      })
    : new Response("No publicly verified archived bot record is available for this ID.\n", {
        status: 404,
        headers: {
          "Content-Type": "text/plain; charset=utf-8",
          "Cache-Control": "public, max-age=300",
          "X-Robots-Tag": "noindex, nofollow",
          "Access-Control-Allow-Origin": "*",
        }
      });
  if (cache) {
    try { await cache.put(cacheRequest, response.clone()); } catch {}
  }
  return response;
}

async function sameToken(left, right) {
  if (!left || !right) return false;
  const enc = new TextEncoder();
  const [a, b] = await Promise.all([
    crypto.subtle.digest("SHA-256", enc.encode(left)),
    crypto.subtle.digest("SHA-256", enc.encode(right)),
  ]);
  const aa = new Uint8Array(a);
  const bb = new Uint8Array(b);
  if (aa.length !== bb.length) return false;
  let diff = 0;
  for (let i = 0; i < aa.length; i++) diff |= aa[i] ^ bb[i];
  return diff === 0;
}

async function sha256Hex(value) {
  const bytes = typeof value === "string" ? new TextEncoder().encode(value) : value;
  const digest = await crypto.subtle.digest("SHA-256", bytes);
  return [...new Uint8Array(digest)].map((b) => b.toString(16).padStart(2, "0")).join("");
}

function safeFilename(value) {
  return String(value || "bot-status-export")
    .replace(/[^a-zA-Z0-9._-]+/g, "_")
    .slice(0, 100);
}

function normalizeStatus(value) {
  if (value && typeof value === "object") {
    value = value.current ?? value.status ?? value.state ?? "";
  }
  const text = String(value || "").trim().toLowerCase();
  return text.slice(0, 48);
}

function unwrapSnapshot(value) {
  if (!value || typeof value !== "object" || Array.isArray(value)) return {};
  let current = value;
  for (let i = 0; i < 4; i++) {
    let moved = false;
    for (const key of ["snapshot", "savedCopy", "character", "bot", "record"]) {
      const nested = current[key];
      if (nested && typeof nested === "object" && !Array.isArray(nested)) {
        current = nested;
        moved = true;
        break;
      }
    }
    if (!moved) {
      const data = current.data;
      if (
        data &&
        typeof data === "object" &&
        !Array.isArray(data) &&
        ["character_id", "characterId", "id", "name", "title"].some((key) => key in data)
      ) {
        current = data;
        moved = true;
      }
    }
    if (!moved) break;
  }
  return current && typeof current === "object" && !Array.isArray(current) ? current : {};
}

function sourceItems(payload) {
  if (Array.isArray(payload)) return payload;
  if (!payload || typeof payload !== "object") return [];
  for (const key of ["savedCopies", "bots", "records", "items", "snapshots"]) {
    if (Array.isArray(payload[key])) return payload[key];
    if (payload[key] && typeof payload[key] === "object") return Object.values(payload[key]);
  }
  if (["character_id", "characterId", "botId", "id"].some((key) => key in payload)) return [payload];
  return [];
}

function findIds(item, raw) {
  return [
    item?.botId,
    item?.characterId,
    item?.character_id,
    item?.id,
    raw?.character_id,
    raw?.characterId,
    raw?.id,
    raw?.uuid,
  ]
    .map((value) => String(value || "").trim().toLowerCase())
    .filter(Boolean);
}

const QOL_NESTED_FIELD_ALIASES = Object.freeze({
  name: "name",
  title: "title",
  description: "description",
  greeting: "greeting",
  personality: "personality",
  scenario: "scenario",
  exampleDialogues: "example_dialogues",
  tags: "tags",
  visibility: "visibility",
  creator: "creator",
  image: "image",
  messageCount: "num_messages",
  rating: "rating_score",
  tokenCount: "token_count",
});

function cleanPublicSnapshot(item, botId) {
  // Only an independent public observation can verify field visibility.
  return {character_id:botId};
}

function extractObservedStatus(item, raw) {
  const candidates = [
    item?.observedStatus,
    item?.currentStatus,
    item?.availability,
    item?.status,
    item?.statusObservation?.status,
    raw?.observedStatus,
    raw?.currentStatus,
    raw?.status,
    raw?.statusObservation?.status,
  ];
  for (const value of candidates) {
    const normalized = normalizeStatus(value);
    if (normalized) return normalized;
  }
  return "";
}

function safeTimestamp(value, fallback) {
  const text = String(value || "").trim();
  const parsed = Date.parse(text);
  return Number.isFinite(parsed) ? new Date(parsed).toISOString() : fallback;
}

function sanitizePublicPayload(payload, nowIso) {
  const items = sourceItems(payload);
  const exportedAt = safeTimestamp(payload?.exportedAt || payload?.createdAt, nowIso);
  const savedCopies = [];
  let malformedCount = 0;
  let problemCount = 0;

  for (const item of items.slice(0, MAX_PUBLIC_BOTS + 1)) {
    if (!item || typeof item !== "object" || Array.isArray(item)) {
      malformedCount++;
      continue;
    }

    const raw = unwrapSnapshot(item);
    const ids = [...new Set(findIds(item, raw))];
    if (!ids.length) {
      malformedCount++;
      continue;
    }

    const botId = ids[0];
    const problems = [];
    if (ids.some((id) => id !== botId)) { malformedCount++; continue; }

    const snapshot = cleanPublicSnapshot(item, botId);
    if (!validArchiveBotId(botId)) {
      malformedCount++;
      continue;
    }

    let serialized;
    try {
      serialized = JSON.stringify(snapshot);
    } catch {
      malformedCount++;
      continue;
    }
    if (new TextEncoder().encode(serialized).byteLength > MAX_PUBLIC_BOT_BYTES) {
      problems.push("record_too_large");
    }

    if (problems.length) problemCount++;

    savedCopies.push({
      botId,
      savedAt: safeTimestamp(
        item.savedAt || item.snapshotAt || item.capturedAt || item.updatedAt,
        exportedAt,
      ),
      observedStatus: extractObservedStatus(item, raw),
      problems,
      snapshot,
    });
  }

  if (items.length > MAX_PUBLIC_BOTS) {
    throw new Error(`too_many_bots:${items.length}`);
  }

  return {
    payload: {
      schemaVersion: 2,
      kind: "spicychat-qol-bot-status-public-submission",
      exportedAt,
      savedCopies,
    },
    malformedCount,
    problemCount,
  };
}

async function decompressGzip(bytes) {
  const stream = new Blob([bytes]).stream().pipeThrough(new DecompressionStream("gzip"));
  const raw = await new Response(stream).arrayBuffer();
  if (raw.byteLength > MAX_PUBLIC_DECOMPRESSED_BYTES) {
    throw new Error("decompressed_upload_too_large");
  }
  return new Uint8Array(raw);
}

async function gzipBytes(bytes) {
  const stream = new Blob([bytes]).stream().pipeThrough(new CompressionStream("gzip"));
  return new Uint8Array(await new Response(stream).arrayBuffer());
}

async function readJsonObject(bucket, key, fallback = null) {
  const object = await bucket.get(key);
  if (!object) return fallback;
  try {
    return await object.json();
  } catch {
    return fallback;
  }
}

async function putJson(bucket, key, value) {
  await bucket.put(key, JSON.stringify(value), {
    httpMetadata: {
      contentType: "application/json; charset=utf-8",
      cacheControl: "no-store",
    },
  });
}

function authToken(request) {
  const auth = request.headers.get("Authorization") || "";
  return auth.startsWith("Bearer ") ? auth.slice(7).trim() : "";
}

async function requireAdmin(request, env) {
  if (!env.IMPORT_TOKEN) return { ok: false, response: json({ ok: false, error: "import_token_not_configured" }, 503) };
  if (!(await sameToken(authToken(request), env.IMPORT_TOKEN))) {
    return { ok: false, response: json({ ok: false, error: "unauthorized" }, 401) };
  }
  return { ok: true };
}

async function enforcePublicRateLimit(env, installId, nowIso, submissionGroupId = "") {
  const installHash = await sha256Hex(installId);
  const key = `${SUB_RATE_PREFIX}/${installHash}.json`;
  const row = (await readJsonObject(env.ARCHIVE_BUCKET, key, {})) || {};
  const cutoff = Date.now() - 24 * 60 * 60 * 1000;
  const recent = (Array.isArray(row.timestamps) ? row.timestamps : []).filter((value) => {
    const t = Date.parse(value);
    return Number.isFinite(t) && t >= cutoff;
  });
  const groups = (Array.isArray(row.groups) ? row.groups : [])
    .filter((value) => {
      const t = Date.parse(value?.at || "");
      return value && typeof value === "object" && Number.isFinite(t) && t >= cutoff;
    })
    .map((value) => ({
      id: String(value.id || "").slice(0, 128),
      at: String(value.at || ""),
      count: Math.max(1, Number(value.count) || 1),
    }))
    .filter((value) => value.id);

  const groupId = String(submissionGroupId || "").trim().slice(0, 128);
  const existingGroup = groupId ? groups.find((value) => value.id === groupId) : null;

  // Multiple chunks created by one user-initiated QoL submission count as one
  // anti-spam event, while still having a hard per-group chunk ceiling.
  if (existingGroup) {
    if (existingGroup.count >= PUBLIC_SUBMISSION_GROUP_MAX_CHUNKS) {
      return {
        ok: false,
        installHash,
        retryAfterSeconds: 24 * 60 * 60,
      };
    }
    existingGroup.count += 1;
    await putJson(env.ARCHIVE_BUCKET, key, {
      schemaVersion: 2,
      installHash,
      timestamps: recent,
      groups,
      lastAt: nowIso,
    });
    return { ok: true, installHash, grouped: true };
  }

  if (recent.length >= PUBLIC_SUBMISSIONS_PER_24H) {
    const oldest = Math.min(...recent.map((v) => Date.parse(v)));
    return {
      ok: false,
      installHash,
      retryAfterSeconds: Math.max(60, Math.ceil((oldest + 24 * 60 * 60 * 1000 - Date.now()) / 1000)),
    };
  }

  recent.push(nowIso);
  if (groupId) groups.push({ id: groupId, at: nowIso, count: 1 });
  await putJson(env.ARCHIVE_BUCKET, key, {
    schemaVersion: 2,
    installHash,
    timestamps: recent,
    groups,
    lastAt: nowIso,
  });
  return { ok: true, installHash, grouped: !!groupId };
}

async function listReviewRows(bucket, prefix, limit = 100) {
  const listed = await bucket.list({ prefix, limit: Math.min(500, Math.max(1, limit)) });
  const rows = [];
  for (const object of listed.objects) {
    const row = await readJsonObject(bucket, object.key, null);
    if (row) rows.push(row);
  }
  rows.sort((a, b) =>
    String(b.submittedAt || b.reviewedAt || "").localeCompare(String(a.submittedAt || a.reviewedAt || "")),
  );
  return rows;
}

async function loadPendingPayload(bucket, submissionId) {
  const key = `${SUB_PENDING_PREFIX}/${submissionId}.json.gz`;
  const object = await bucket.get(key);
  if (!object) return null;
  const bytes = new Uint8Array(await object.arrayBuffer());
  const raw = bytes[0] === 0x1f && bytes[1] === 0x8b ? await decompressGzip(bytes) : bytes;
  return JSON.parse(new TextDecoder().decode(raw));
}

// This dedicated analytics-only heartbeat is independent of long scanner jobs
// and Pages publishing. It never grants more headroom than the existing upload
// cutoff. Missing, malformed, stale or unavailable metrics always fail closed.
const SUBMISSION_QUOTA_URL = "https://raw.githubusercontent.com/drachescript/spicychat-archive/main/data/r2-submission-usage.json";
const SUBMISSION_SCAN_QUOTA_URL = "https://raw.githubusercontent.com/drachescript/spicychat-archive/main/data/r2-usage.json";
const SUBMISSION_QUOTA_MAX_AGE_MS = 2 * 60 * 60 * 1000;
const SUBMISSION_CLASS_A_CUTOFF = 980000;

export function evaluateSubmissionQuota(status, now = Date.now()) {
  const checked = Date.parse(status?.checkedAt);
  if (!Number.isFinite(checked) || now < checked || now - checked > SUBMISSION_QUOTA_MAX_AGE_MS)
    return { acceptingUploads: false, reason: "quota_snapshot_stale" };
  const checkedAt = new Date(checked).toISOString();
  const result = (acceptingUploads, reason) => ({ acceptingUploads, reason, checkedAt });
  if (status.schemaVersion !== 1 || status.billingCycleVerified !== true ||
      status.billingWindowAllowed !== true || status.selectedMode !== "r2")
    return result(false, "quota_guard_paused");
  // Never carry a snapshot from the prior billing period across the verified
  // monthly reset boundary (the Archive bills on day 28, UTC).
  const period = new Date(now);
  if (period.getUTCDate() < 28) period.setUTCMonth(period.getUTCMonth() - 1, 28);
  else period.setUTCDate(28);
  period.setUTCHours(0, 0, 0, 0);
  if (Date.parse(status.monthStart) !== period.getTime())
    return result(false, "quota_billing_period_mismatch");
  const {classA, classB, storageBytes} = status.usage || {};
  const {classAPause, classBPause, storagePauseBytes} = status.limits || {};
  const valid = n => Number.isSafeInteger(n) && n >= 0;
  if (![classA, classB, storageBytes, classAPause, classBPause, storagePauseBytes].every(valid) ||
      !classAPause || !classBPause || !storagePauseBytes)
    return result(false, "quota_metrics_unavailable");
  if (classA >= Math.min(SUBMISSION_CLASS_A_CUTOFF, classAPause) ||
      classB >= classBPause || storageBytes >= storagePauseBytes)
    return result(false, "quota_guard_paused");
  return result(true, "ready");
}

// An analytics-only token is optional and must never be the deployment token.
// A fresh explicit pause always wins. The direct fallback refreshes actual
// account-wide counters, not the timestamp of an old snapshot.
const QUOTA_QUERY = `query ArchiveUploadQuota($accountTag: string!, $startDate: Time!, $endDate: Time!) {
 viewer { accounts(filter: {accountTag: $accountTag}) {
 r2OperationsAdaptiveGroups(limit: 10000, filter: {datetime_geq: $startDate, datetime_leq: $endDate}) {
 sum { requests } dimensions { actionType } }
 r2StorageAdaptiveGroups(limit: 10000, filter: {datetime_geq: $startDate, datetime_leq: $endDate}, orderBy: [datetime_DESC]) {
 max { payloadSize metadataSize } dimensions { bucketName datetime } }
 } }
}`;
const validQuotaCount = n => Number.isSafeInteger(n) && n >= 0;
export function parseUploadQuotaAnalytics(payload) {
  const accounts=payload?.data?.viewer?.accounts;
  if(payload?.errors?.length || !Array.isArray(accounts) || accounts.length!==1) throw Error("metrics");
  const operations=accounts[0].r2OperationsAdaptiveGroups, storage=accounts[0].r2StorageAdaptiveGroups;
  if(!Array.isArray(operations)||!operations.length||operations.length>=10000||
     !Array.isArray(storage)||!storage.length||storage.length>=10000) throw Error("metrics");
  let classA=0,classB=0;
  const latest=new Map();
  for(const row of operations){
    const name=row?.dimensions?.actionType, n=row?.sum?.requests;
    if(typeof name!=="string"||!name||!validQuotaCount(n))throw Error("metrics");
    const action=name.toLowerCase().replace(/[^a-z0-9]/g,"");
    if(/^(get|head|usage)/.test(action))classB+=n;
    else if(!/^(delete|abort)/.test(action))classA+=n;
  }
  for(const row of storage){
    const {bucketName,datetime}=row?.dimensions||{}, at=Date.parse(datetime);
    const {payloadSize,metadataSize}=row?.max||{};
    if(typeof bucketName!=="string"||!bucketName||!Number.isFinite(at)||
       !validQuotaCount(payloadSize)||!validQuotaCount(metadataSize))throw Error("metrics");
    if(!latest.has(bucketName)||latest.get(bucketName).at<at)latest.set(bucketName,{at,size:payloadSize+metadataSize});
  }
  const storageBytes=[...latest.values()].reduce((n,v)=>n+v.size,0);
  if(![classA,classB,storageBytes].every(validQuotaCount))throw Error("metrics");
  return {classA,classB,storageBytes};
}
let quotaDirectCache, quotaDirectFlight;
async function directUploadQuota(policy,env,now){
  // Require a previously verified current-period policy. A stale denial is
  // not automatically cleared; only the normal governor can reopen it.
  if(!env?.R2_ANALYTICS_READ_TOKEN||!env?.R2_ANALYTICS_ACCOUNT_ID||
    !evaluateSubmissionQuota(policy,Date.parse(policy?.checkedAt)).acceptingUploads||
    now-Date.parse(policy?.checkedAt)>24*3600000||
    !evaluateSubmissionQuota({...policy,checkedAt:new Date(now).toISOString()},now).acceptingUploads) return null;
  const key=JSON.stringify([policy.checkedAt,policy.monthStart,policy.limits]);
  if(quotaDirectCache?.key===key && now-quotaDirectCache.at<300000)return quotaDirectCache.result;
  if(quotaDirectFlight?.key===key)return quotaDirectFlight.promise;
  const promise=(async()=>{
    let result;
    try{
      const r=await fetch("https://api.cloudflare.com/client/v4/graphql",{
        method:"POST", headers:{"Authorization":"Bearer "+env.R2_ANALYTICS_READ_TOKEN,"Content-Type":"application/json"},
        body:JSON.stringify({query:QUOTA_QUERY,variables:{accountTag:env.R2_ANALYTICS_ACCOUNT_ID,startDate:policy.monthStart,endDate:new Date(now).toISOString()}}),
        signal:AbortSignal.timeout(10000)
      });
      if(!r.ok)throw Error("metrics");
      const usage=parseUploadQuotaAnalytics(await r.json());
      // Delayed/revised provider counters must not manufacture new headroom.
      for(const k of ["classA","classB","storageBytes"])usage[k]=Math.max(usage[k],policy.usage[k]);
      result={...evaluateSubmissionQuota({...policy,checkedAt:new Date(now).toISOString(),usage},now),source:"cloudflare-analytics"};
    }catch{result={acceptingUploads:false,reason:"quota_metrics_unavailable"};}
    quotaDirectCache={key,at:now,result};
    return result;
  })();
  quotaDirectFlight={key,promise};
  try{return await promise;}finally{if(quotaDirectFlight?.promise===promise)quotaDirectFlight=null;}
}
export async function submissionQuotaStatus(env={},now=Date.now()) {
  const sources=await Promise.all([SUBMISSION_QUOTA_URL,SUBMISSION_SCAN_QUOTA_URL].map(async(url,index)=>{
    try{
      const r=await fetch(url,{cf:{cacheTtl:60,cacheEverything:true},signal:AbortSignal.timeout(8000)});
      if(!r.ok)return null;
      const status=await r.json(), at=Date.parse(status?.checkedAt);
      if(!Number.isFinite(at)||at>now)return null;
      return {status,at,source:index?"scanner":"heartbeat"};
    }catch{return null;}
  }));
  const ordered=sources.filter(Boolean).sort((a,b)=>b.at-a.at ||
    Number(evaluateSubmissionQuota(a.status,now).acceptingUploads)-Number(evaluateSubmissionQuota(b.status,now).acceptingUploads));
  if(!ordered.length)return {acceptingUploads:false,reason:"quota_snapshot_unavailable"};
  const latest=ordered[0], result=evaluateSubmissionQuota(latest.status,now);
  if(result.reason!=="quota_snapshot_stale")return {...result,source:latest.source};
  return (await directUploadQuota(latest.status,env,now)) || result;
}
async function submissionWritesAllowed(env) {
  return (await submissionQuotaStatus(env)).acceptingUploads;
}
function submissionPaused(){return json({ok:false,error:"archive_writes_temporarily_paused"},503);}

async function handlePublicSubmission(request, env) {
  const announced = Number(request.headers.get("Content-Length") || 0);
  if (announced > MAX_PUBLIC_UPLOAD_BYTES) {
    return json({ ok: false, error: "upload_too_large", maxBytes: MAX_PUBLIC_UPLOAD_BYTES }, 413);
  }

  const installId = String(request.headers.get("X-Install-Id") || "").trim();
  if (installId.length < 16 || installId.length > 256) {
    return json({ ok: false, error: "missing_or_invalid_install_id" }, 400);
  }

  const now = new Date();
  const nowIso = now.toISOString();
  const submissionGroupId = String(request.headers.get("X-Submission-Group") || "").trim();
  if (!(await submissionWritesAllowed(env))) return submissionPaused();
  const rate = await enforcePublicRateLimit(env, installId, nowIso, submissionGroupId);
  if (!rate.ok) {
    return new Response(
      JSON.stringify({
        ok: false,
        error: "rate_limited",
        retryAfterSeconds: rate.retryAfterSeconds,
      }),
      {
        status: 429,
        headers: {
          "Content-Type": "application/json; charset=utf-8",
          "Retry-After": String(rate.retryAfterSeconds),
          "Cache-Control": "no-store",
          ...corsHeaders(),
        },
      },
    );
  }

  const body = new Uint8Array(await request.arrayBuffer());
  if (!body.byteLength) return json({ ok: false, error: "empty_upload" }, 400);
  if (body.byteLength > MAX_PUBLIC_UPLOAD_BYTES) {
    return json({ ok: false, error: "upload_too_large", maxBytes: MAX_PUBLIC_UPLOAD_BYTES }, 413);
  }

  try {
    const isGzip =
      request.headers.get("Content-Encoding")?.toLowerCase() === "gzip" ||
      (body.length >= 2 && body[0] === 0x1f && body[1] === 0x8b);
    const raw = isGzip ? await decompressGzip(body) : body;
    if (raw.byteLength > MAX_PUBLIC_DECOMPRESSED_BYTES) {
      return json({ ok: false, error: "decompressed_upload_too_large" }, 413);
    }

    const parsed = JSON.parse(new TextDecoder().decode(raw));
    const sanitized = sanitizePublicPayload(parsed, nowIso);

    if (!sanitized.payload.savedCopies.length) {
      return json({ ok: false, error: "no_usable_bot_snapshots" }, 400);
    }

    const submissionId = crypto.randomUUID();
    const sanitizedBytes = new TextEncoder().encode(JSON.stringify(sanitized.payload));
    const compressed = await gzipBytes(sanitizedBytes);

    await env.ARCHIVE_BUCKET.put(`${SUB_PENDING_PREFIX}/${submissionId}.json.gz`, compressed, {
      httpMetadata: {
        contentType: "application/gzip",
        cacheControl: "no-store",
      },
      customMetadata: {
        source: "public-qol-bot-status-submission",
        submittedAt: nowIso,
      },
    });

    const meta = {
      schemaVersion: 1,
      publicSubmissionVersion: 2,
      submissionId,
      status: "pending-analysis",
      submittedAt: nowIso,
      exportedAt: sanitized.payload.exportedAt,
      botCount: sanitized.payload.savedCopies.length,
      malformedCount: sanitized.malformedCount,
      problemCount: sanitized.problemCount,
      sizeBytes: compressed.byteLength,
      installHash: rate.installHash,
      filename: "public-bot-hints.json",
      analysisReady: false,
    };
    await putJson(env.ARCHIVE_BUCKET, `${SUB_PENDING_META_PREFIX}/${submissionId}.json`, meta);

    return json(
      {
        ok: true,
        pendingReview: true,
        submissionId,
        botCount: meta.botCount,
        malformedDropped: meta.malformedCount,
        problemRecords: meta.problemCount,
        bytes: meta.sizeBytes,
      },
      202,
    );
  } catch (error) {
    const message = String(error?.message || error);
    if (message.startsWith("too_many_bots:")) {
      return json(
        {
          ok: false,
          error: "too_many_bots",
          maxBots: MAX_PUBLIC_BOTS,
          received: Number(message.split(":")[1] || 0),
        },
        413,
      );
    }
    if (message === "decompressed_upload_too_large") {
      return json({ ok: false, error: message }, 413);
    }
    return json({ ok: false, error: "invalid_export" }, 400);
  }
}

async function handleAdminList(request, env, url) {
  const auth = await requireAdmin(request, env);
  if (!auth.ok) return auth.response;
  if (!(await submissionWritesAllowed(env))) return submissionPaused();

  const status = String(url.searchParams.get("status") || "pending").toLowerCase();
  const limit = Number(url.searchParams.get("limit") || 100);
  let prefix;
  if (status === "pending") prefix = `${SUB_PENDING_META_PREFIX}/`;
  else if (status === "approved") prefix = `${SUB_APPROVED_PREFIX}/`;
  else if (status === "rejected") prefix = `${SUB_REJECTED_PREFIX}/`;
  else return json({ ok: false, error: "invalid_status" }, 400);

  const rows = await listReviewRows(env.ARCHIVE_BUCKET, prefix, limit);
  return json({ ok: true, status, submissions: rows });
}

async function findReviewRecord(bucket, submissionId) {
  const locations = [
    ["pending", `${SUB_PENDING_META_PREFIX}/${submissionId}.json`],
    ["approved", `${SUB_APPROVED_PREFIX}/${submissionId}.json`],
    ["rejected", `${SUB_REJECTED_PREFIX}/${submissionId}.json`],
  ];
  for (const [status, key] of locations) {
    const row = await readJsonObject(bucket, key, null);
    if (row) return { status, row };
  }
  return null;
}

function safeReviewAssessment(row){
  if(!row)return null;
  return {botId:validArchiveBotId(row.botId),classification:["new","known","changed","exact_duplicate","problem"].includes(row.classification)?row.classification:"problem",safe:row.safe===true,unavailableHistory:row.unavailableHistory===true,diffFields:[],problems:[]};
}
async function handleAdminDetail(request, env, submissionId, url) {
  const auth = await requireAdmin(request, env);
  if (!auth.ok) return auth.response;

  const found = await findReviewRecord(env.ARCHIVE_BUCKET, submissionId);
  if (!found) return json({ ok: false, error: "submission_not_found" }, 404);

  if (found.status !== "pending") {
    return json({ ok: true, status: found.status, submission: found.row });
  }

  const meta = found.row;
  const analysis = await readJsonObject(
    env.ARCHIVE_BUCKET,
    `${SUB_ANALYSIS_PREFIX}/${submissionId}.json`,
    null,
  );

  const offset = Math.max(0, Number(url.searchParams.get("offset") || 0));
  const limit = Math.min(200, Math.max(1, Number(url.searchParams.get("limit") || 100)));
  const payload = await loadPendingPayload(env.ARCHIVE_BUCKET, submissionId);
  if (!payload) return json({ ok: false, error: "pending_payload_missing" }, 409);

  const items = Array.isArray(payload.savedCopies) ? payload.savedCopies : [];
  const assessments = new Map(
    (analysis?.records || []).map((row) => [String(row.botId || "").toLowerCase(), row]),
  );
  const page = items.slice(offset, offset + limit).map((item) => ({
    botId:validArchiveBotId(item.botId),
    savedAt:safeTimestamp(item.savedAt,null),
    snapshot:{character_id:validArchiveBotId(item.botId)},
    assessment: safeReviewAssessment(assessments.get(String(item.botId || "").toLowerCase())),
  }));

  return json({
    ok: true,
    status: "pending",
    submission: meta,
    analysis:analysis?{schemaVersion:2,breakdown:analysis.breakdown,records:(analysis.records||[]).map(safeReviewAssessment)}:null,
    records: page,
    offset,
    limit,
    totalRecords: items.length,
    hasMore: offset + page.length < items.length,
  });
}

async function moveRejectedPayload(bucket, submissionId) {
  const sourceKey = `${SUB_PENDING_PREFIX}/${submissionId}.json.gz`;
  const object = await bucket.get(sourceKey);
  if (!object) return null;

  const bytes = await object.arrayBuffer();
  const key = `${SUB_REJECTED_PAYLOAD_PREFIX}/${Date.now()}-${submissionId}.json.gz`;
  await bucket.put(key, bytes, {
    httpMetadata: {
      contentType: "application/gzip",
      cacheControl: "no-store",
    },
    customMetadata: {
      rejectedAt: new Date().toISOString(),
      deleteAfterDays: "7",
    },
  });
  await bucket.delete(sourceKey);
  return key;
}

async function clearPending(bucket, submissionId, { keepPayload = false } = {}) {
  const keys = [
    `${SUB_PENDING_META_PREFIX}/${submissionId}.json`,
    `${SUB_ANALYSIS_PREFIX}/${submissionId}.json`,
  ];
  if (!keepPayload) keys.push(`${SUB_PENDING_PREFIX}/${submissionId}.json.gz`);
  await bucket.delete(keys);
}

async function handleAdminAction(request, env, submissionId) {
  const auth = await requireAdmin(request, env);
  if (!auth.ok) return auth.response;
  if (!(await submissionWritesAllowed(env))) return submissionPaused();

  const meta = await readJsonObject(
    env.ARCHIVE_BUCKET,
    `${SUB_PENDING_META_PREFIX}/${submissionId}.json`,
    null,
  );
  if (!meta) return json({ ok: false, error: "pending_submission_not_found" }, 404);

  let body;
  try {
    body = await request.json();
  } catch {
    return json({ ok: false, error: "invalid_action_body" }, 400);
  }

  const action = String(body?.action || "").toLowerCase();
  const nowIso = new Date().toISOString();

  if (action === "reject") {
    const rejectedPayloadKey = null;
    const review = {
      schemaVersion: 1,
      submissionId,
      status: "rejected",
      submittedAt: meta.submittedAt,
      reviewedAt: nowIso,
      botCount: meta.botCount,
      sizeBytes: meta.sizeBytes,
      breakdown: meta.breakdown || null,
      reason: String(body?.reason || "").slice(0, 500),
      rejectedPayloadKey,
      rejectedPayloadDeleteAfter: null,
    };
    await putJson(env.ARCHIVE_BUCKET, `${SUB_REJECTED_PREFIX}/${submissionId}.json`, review);
    await clearPending(env.ARCHIVE_BUCKET, submissionId);
    return json({ ok: true, submission: review });
  }

  if (!["approve-safe", "approve-selected"].includes(action)) {
    return json({ ok: false, error: "invalid_action" }, 400);
  }

  const analysis = await readJsonObject(
    env.ARCHIVE_BUCKET,
    `${SUB_ANALYSIS_PREFIX}/${submissionId}.json`,
    null,
  );
  if (!analysis || !meta.analysisReady) {
    return json({ ok: false, error: "analysis_pending" }, 409);
  }

  const payload = await loadPendingPayload(env.ARCHIVE_BUCKET, submissionId);
  if (!payload) return json({ ok: false, error: "pending_payload_missing" }, 409);

  const assessmentById = new Map(
    (analysis.records || []).map((row) => [String(row.botId || "").toLowerCase(), row]),
  );
  const selected = new Set(
    Array.isArray(body?.selectedBotIds)
      ? body.selectedBotIds.map((id) => String(id || "").toLowerCase()).filter(Boolean)
      : [],
  );

  const accepted = [];
  const skipped = [];

  for (const item of payload.savedCopies || []) {
    const botId = String(item.botId || "").toLowerCase();
    const assessment = assessmentById.get(botId);
    const wanted = action === "approve-safe" ? true : selected.has(botId);

    if (!wanted) continue;
    if (!assessment || !assessment.safe || assessment.classification === "exact_duplicate") {
      skipped.push({
        botId,
        reason: !assessment
          ? "missing_analysis"
          : assessment.classification === "exact_duplicate"
            ? "exact_duplicate"
            : "problem_record",
      });
      continue;
    }

    // Keep only the established import contract. observedStatus/problems are
    // review-only metadata and never enter the live import queue.
    if (!validArchiveBotId(botId)) continue;
    accepted.push({
      botId,
      savedAt: safeTimestamp(item.savedAt,nowIso),
      snapshot: {character_id:botId},
    });
  }

  if (accepted.length) {
    const queuePayload = {
      schemaVersion: 1,
      kind: "spicychat-qol-bot-status-public-approved",
      exportedAt: payload.exportedAt,
      approvedAt: nowIso,
      submissionId,
      savedCopies: accepted,
    };
    const bytes = new TextEncoder().encode(JSON.stringify(queuePayload));
    const gz = await gzipBytes(bytes);
    const stamp = nowIso.replace(/[:.]/g, "-");
    await env.ARCHIVE_BUCKET.put(
      `${QUEUE_PREFIX}/${stamp}-public-${submissionId}.json.gz`,
      gz,
      {
        httpMetadata: {
          contentType: "application/gzip",
          cacheControl: "no-store",
        },
        customMetadata: {
          source: "approved-public-qol-submission",
          submissionId,
          approvedAt: nowIso,
        },
      },
    );
  }

  const review = {
    schemaVersion: 1,
    submissionId,
    status: "approved",
    mode: action,
    submittedAt: meta.submittedAt,
    reviewedAt: nowIso,
    originalBotCount: meta.botCount,
    acceptedCount: accepted.length,
    skippedCount: skipped.length,
    skipped: skipped.slice(0, 250),
    breakdown: meta.breakdown || analysis.breakdown || null,
  };
  await putJson(env.ARCHIVE_BUCKET, `${SUB_APPROVED_PREFIX}/${submissionId}.json`, review);
  await clearPending(env.ARCHIVE_BUCKET, submissionId);

  return json({
    ok: true,
    submission: review,
    queuedForImport: accepted.length,
  });
}

async function cleanupRejectedPayloads(env) {
  const cutoff = Date.now() - REJECTED_PAYLOAD_RETENTION_MS;
  let cursor;
  let deleted = 0;

  do {
    const listed = await env.ARCHIVE_BUCKET.list({
      prefix: `${SUB_REJECTED_PAYLOAD_PREFIX}/`,
      limit: 500,
      cursor,
    });
    const expired = listed.objects
      .filter((object) => {
        const uploaded = object.uploaded ? new Date(object.uploaded).getTime() : 0;
        return uploaded && uploaded < cutoff;
      })
      .map((object) => object.key);

    if (expired.length) {
      await env.ARCHIVE_BUCKET.delete(expired);
      deleted += expired.length;
    }
    cursor = listed.truncated ? listed.cursor : undefined;
  } while (cursor);

  return deleted;
}

const TRANSLATION_MAX_ITEMS = 200;
const TRANSLATION_MAX_TEXT_CHARS = 1200;
const TRANSLATION_MAX_TOTAL_CHARS = 30000;
const TRANSLATION_ALLOWED_ORIGINS = new Set([
  "https://spicychatarchive.drache.uk",
  "https://drachescript.github.io",
]);

async function mapWithConcurrency(items, limit, mapper) {
  const output = new Array(items.length);
  let cursor = 0;
  async function worker() {
    while (true) {
      const index = cursor++;
      if (index >= items.length) return;
      try { output[index] = await mapper(items[index], index); }
      catch (error) { output[index] = { id: items[index]?.id || "", error: String(error?.message || error || "translation_failed") }; }
    }
  }
  await Promise.all(Array.from({ length: Math.min(limit, items.length) }, () => worker()));
  return output;
}

async function translateTextCached(text, target = "en") {
  const cacheKey = await sha256Hex(`${target}\u0000${text}`);
  const cache = caches.default;
  const request = new Request(`https://translation-cache.spicychatarchive.invalid/v1/${cacheKey}`);
  const cached = await cache.match(request);
  if (cached) return cached.json();

  const url = new URL("https://translate.googleapis.com/translate_a/single");
  url.searchParams.set("client", "gtx");
  url.searchParams.set("sl", "auto");
  url.searchParams.set("tl", target);
  url.searchParams.set("dt", "t");
  url.searchParams.set("q", text);
  const response = await fetch(url.toString(), { headers: { "User-Agent": "SpicyChatArchive/1.0" } });
  if (!response.ok) throw new Error(`translate_upstream_${response.status}`);
  const payload = await response.json();
  const translated = Array.isArray(payload?.[0]) ? payload[0].map(part => String(part?.[0] || "")).join("") : "";
  const result = { translated: translated || text, sourceLanguage: String(payload?.[2] || "") };
  await cache.put(request, new Response(JSON.stringify(result), {
    headers: { "Content-Type": "application/json; charset=utf-8", "Cache-Control": "public, max-age=2592000" },
  }));
  return result;
}

async function handleTranslation(request) {
  const origin = String(request.headers.get("Origin") || "");
  if (!TRANSLATION_ALLOWED_ORIGINS.has(origin)) return json({ ok: false, error: "origin_not_allowed" }, 403);
  let body;
  try { body = await request.json(); }
  catch { return json({ ok: false, error: "invalid_json" }, 400); }
  const target = String(body?.target || "en").toLowerCase();
  if (target !== "en") return json({ ok: false, error: "unsupported_target" }, 400);
  const incoming = Array.isArray(body?.items) ? body.items.slice(0, TRANSLATION_MAX_ITEMS) : [];
  if (!incoming.length) return json({ ok: true, items: [] });
  const items = [];
  let totalChars = 0;
  for (const item of incoming) {
    const id = String(item?.id || "").slice(0, 160);
    const text = String(item?.text || "").trim().slice(0, TRANSLATION_MAX_TEXT_CHARS);
    if (!id || !text) continue;
    totalChars += text.length;
    if (totalChars > TRANSLATION_MAX_TOTAL_CHARS) return json({ ok: false, error: "translation_batch_too_large" }, 413);
    items.push({ id, text });
  }
  const translated = await mapWithConcurrency(items, 6, async item => ({ id: item.id, ...(await translateTextCached(item.text, target)) }));
  return json({ ok: true, items: translated });
}

// Public read-view telemetry. No R2 operations and no personal identifiers.
const VIEW_ORIGIN = 'https://spicychatarchive.drache.uk';
const VIEW_ID_RE = /^[a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12}$/;
function viewCors(origin) {
  return {
    'Access-Control-Allow-Origin': origin === VIEW_ORIGIN ? VIEW_ORIGIN : 'null',
    'Access-Control-Allow-Methods': 'POST, OPTIONS',
    'Access-Control-Allow-Headers': 'Content-Type',
    'Vary': 'Origin',
    'Cache-Control': 'no-store',
  };
}
async function handleBotView(request, env) {
  const origin = request.headers.get('Origin');
  if (origin !== VIEW_ORIGIN) {
    return new Response(null, {status: 403, headers: viewCors(origin)});
  }
  const type = (request.headers.get('Content-Type') || '').split(';')[0].toLowerCase().trim();
  if (type !== 'text/plain' || Number(request.headers.get('Content-Length') || '0') > 80) {
    return new Response(null, {status: 415, headers: viewCors(origin)});
  }
  const id = (await request.text()).trim().toLowerCase();
  if (!VIEW_ID_RE.test(id)) {
    return new Response(null, {status: 400, headers: viewCors(origin)});
  }
  if (!env.BOT_VIEWS_ANALYTICS?.writeDataPoint) {
    return new Response(null, {status: 503, headers: viewCors(origin)});
  }
  try {
    // One anonymous event; index is bot UUID to support per-bot aggregation.
    env.BOT_VIEWS_ANALYTICS.writeDataPoint({
      indexes: [id],
      blobs: ['bot-detail'],
      doubles: [1],
    });
  } catch {
    return new Response(null, {status: 503, headers: viewCors(origin)});
  }
  return new Response(null, {status: 204, headers: viewCors(origin)});
}


// Public, bounded, batched theme lookup for QoL or the Archive website.
// No authenticated account data, per-bot reads, browsing telemetry or ratings.
const COMMUNITY_TAGS_MAX_IDS = 80;
const COMMUNITY_MANIFEST_KEY = "indexes/community-tags/manifest.json";

async function cachedCommunityIndex(env, key, cacheId, seconds = 180) {
  // In Workers, share repeated public index reads across browser sessions.
  // In local tests, operate correctly without the Cache API.
  const cache = typeof caches !== "undefined" ? caches.default : null;
  const req = new Request("https://archive-community-cache.invalid/" + cacheId);
  if (cache) {
    const hit = await cache.match(req);
    if (hit) {
      try { return await hit.json(); } catch {}
    }
  }
  const data = await readArchiveJson(env.ARCHIVE_BUCKET, key);
  if (data && cache) {
    await cache.put(req, new Response(JSON.stringify(data), {
      headers: { "Content-Type": "application/json",
                 "Cache-Control": "public, max-age=" + seconds }
    }));
  }
  return data;
}

async function communityTagManifest(env) {
  const data = await cachedCommunityIndex(env, COMMUNITY_MANIFEST_KEY,
                                           "current-manifest", 120);
  return data && data.schemaVersion === 1 && data.complete === true &&
    /^[a-f0-9]{20}$/.test(data.snapshot || "") &&
    data.shardPrefix === "indexes/community-tags/snapshots/" + data.snapshot
    ? data : null;
}

async function handleCommunityTagLookup(request, env) {
  let body;
  try {
    const raw = await request.text();
    if (raw.length > 10000) return json({ ok: false, error: "request_too_large" }, 413);
    body = JSON.parse(raw);
  } catch { return json({ ok: false, error: "invalid_json" }, 400); }
  if (!Array.isArray(body?.ids) || body.ids.length < 1 ||
      body.ids.length > COMMUNITY_TAGS_MAX_IDS ||
      body.ids.some(id => typeof id !== "string" || !validArchiveBotId(id))) {
    return json({ ok: false, error: "invalid_ids", maxIds: COMMUNITY_TAGS_MAX_IDS }, 400);
  }
  const ids = [...new Set(body.ids.map(validArchiveBotId))];
  const manifest = await communityTagManifest(env);
  if (!manifest) return json({ ok: false, error: "community_index_unavailable",
                               unknownUntilAvailable: true }, 503);
  const shards = [...new Set(ids.map(id => id[0]))];
  const loaded = await Promise.all(shards.map(async hex => {
    const key = manifest.shardPrefix + "/" + hex + ".json";
    const result = await cachedCommunityIndex(env, key, manifest.snapshot + "/" + hex, 3600);
    if (!result || result.snapshot !== manifest.snapshot ||
        result.schemaVersion !== 1 || !result.bots || typeof result.bots !== "object") {
      throw Error("Unavailable index shard");
    }
    return [hex, result.bots];
  })).catch(() => null);
  if (!loaded) return json({ ok: false, error: "community_shard_unavailable",
                             unknownUntilAvailable: true }, 503);
  const byHex = Object.fromEntries(loaded);
  const matches = Object.create(null);
  for (const id of ids) {
    const record = byHex[id[0]]?.[id];
    if (record && Array.isArray(record.signals)) matches[id] = record;
  }
  return json({
    ok: true, schemaVersion: 1, complete: true,
    snapshot: manifest.snapshot, generatedAt: manifest.generatedAt,
    coverage: manifest.coverage || {},
    matches, checked: ids.length, matched: Object.keys(matches).length,
    note: "No match means UNKNOWN; rule candidates and historical tags are not verified themes."
  });
}

// Historical reference metadata only. No native requests, R2 writes, lists,
// lastKnown fallbacks, definition text, or unverified import snapshots.
const REF_CONTRACT = "archive-reference-metadata-v1";
const REF_TYPES = new Set(["chatbot", "lorebook", "rulebook", "groupChat", "persona"]);
const REF_SOURCES = new Set([...PUBLIC_ARCHIVE_SOURCES,"typesense:latest"]);
const REF_HISTORY_LIMIT = 100;
const REF_RECORD_LIMIT = 8 * 1024 * 1024;
const REF_CATALOG_LIMIT = 32 * 1024 * 1024;
const REF_RESPONSE_LIMIT = 128 * 1024;
const REF_BOOK_CACHE = new Map();
const REF_BOOK_FAILURES = new Map();
const REF_PENDING = new Map();
let refActive = 0, refWindow = 0, refReads = 0;

function refIso(value) {
  if (typeof value !== "string" || !/^\d{4}-\d{2}-\d{2}T/.test(value) ||
      !/(?:Z|[+-]\d{2}:\d{2})$/.test(value)) return null;
  const t = Date.parse(value);
  return Number.isFinite(t) ? new Date(t).toISOString() : null;
}
// Native date fields from Typesense may be Unix milliseconds. Never apply
// numeric conversion to observation, snapshot, filter or cache timestamps.
function refNativeIso(value) {
  if(Number.isSafeInteger(value)&&value>=946684800000&&value<4102444800000)return new Date(value).toISOString();
  return refIso(value);
}
function refString(v, limit = 6000) {
  return typeof v === "string" && v.trim() && v.length <= limit ? v : null;
}
function refNumber(v) { return typeof v === "number" && Number.isFinite(v) ? v : null; }
function refCount(v) { return Number.isSafeInteger(v) && v >= 0 ? v : null; }
function refTags(v) {
  return Array.isArray(v) && v.length <= 80 &&
    v.every(x => typeof x === "string" && x.length <= 120) ? v : null;
}
function refObservation(value = null, source = null, at = null, field = null, state = null) {
  return {value, state:state || (value === null ? "missing" : "observed"),
    observedAt:refIso(at), source, nativeField:field, historical:value === null ? null : true};
}
function refLatest(values) { return values.map(refIso).filter(Boolean).sort().at(-1) || null; }
function refAvailability() {
  return {currentVerified:"unknown",currentVerifiedAt:null,lastObservedStatus:"unknown",
    lastObservedAt:null,source:null,publicIndexMatch:null,historicallyPublic:null};
}
function refBase(type,id,result) {
  return {schemaVersion:1,contract:REF_CONTRACT,resource:{id,creationType:type},
    result,servedAt:new Date().toISOString(),
    metadata:Object.fromEntries(["name","title","description","creatorUsername","creatorId","tags",
      "createdAt","publishedAt","updatedAt","is_nsfw","avatar_is_nsfw","publicNsfwTag"].map(k=>[k,refObservation()])),
    metrics:{messageCount:refObservation(),ratingScoreRaw:refObservation(),ratingScoreInterpretation:"unverified"},
    availability:refAvailability(),
    archive:{firstSeenAt:null,lastSeenAt:null,lastChangeAt:null,standaloneRecordAvailable:null,
      metadataHistoryAvailable:null,metricHistoryAvailable:null,indexGeneratedAt:null},
    associations:{coverage:"not-collected",observations:[],
      sourceUrl:"https://spicychatarchive.drache.uk/data/public-relationships.json"},
    history:{coverage:"not-collected",truncated:false,observations:[]},
    coverage:{availableFields:[],missingFields:[],ambiguousFields:[],notApplicableFields:[],
      sources:[],limitations:["Historical observations only; no live native availability or ownership verification.",
      "Relationships are available separately; no current attachment verification.",
      "Missing evidence does not establish deletion, private status or zero."]}};
}
function refFinalize(out) {
  const entries=[...Object.entries(out.metadata),...Object.entries(out.metrics).filter(([,v])=>v && typeof v==="object")];
  for(const [key,obs] of entries) {
    const target=obs.state==="observed"?"availableFields":obs.state==="ambiguous"?"ambiguousFields":
      obs.state==="not-applicable"?"notApplicableFields":"missingFields";
    out.coverage[target].push(key);
    if(obs.source && !out.coverage.sources.includes(obs.source))out.coverage.sources.push(obs.source);
  }
  if(out.availability.source && !out.coverage.sources.includes(out.availability.source))out.coverage.sources.push(out.availability.source);
  return out;
}
function refBot(record,id,recommendations=false) {
  const out=refBase("chatbot",id,"no-public-evidence");
  if(!record || record.id!==id || !verifiedArchivedPublic(record)) return out;
  // Only crawler snapshots that were public by source or explicit visibility.
  // A detail snapshot lacking explicit public visibility is not used: it may
  // be link-accessible without being indexed. No fallback to merged lastKnown.
  const snapshots=Object.entries(record.current || {}).filter(([source,row])=>
    REF_SOURCES.has(source) && row && typeof row==="object" && !Array.isArray(row) &&
    (source==="character-api" ? row.visibility==="public" : (row.visibility==null || row.visibility==="public")) &&
    row.type!=="META" && (!row.character_id || row.character_id===id))
    .map(([source,row])=>({source,row,at:refIso(record.sources?.[source]?.lastSeenAt)}))
    .sort((a,b)=>(b.at||"").localeCompare(a.at||""));
  const publicEvents=(Array.isArray(record.availabilityHistory)?record.availabilityHistory:[])
    .filter(x=>x?.status==="public" && REF_SOURCES.has(x.source) && refIso(x.from));
  if(!publicEvents.length||(recommendations&&!snapshots.some(s=>s.at))) return out;
  out.result="found";
  if(recommendations && record.status?.current==="public")out.recommendationClassification=recClassification(snapshots);
  const mapping={name:["name"],title:["title"],description:["description"],creatorUsername:["creator_username"],
    creatorId:["creator_id","creator_user_id"],tags:["tags"],createdAt:["createdAt","created_at"],
    publishedAt:["publishedAt","published_at"],updatedAt:["updatedAt","updated_at"],is_nsfw:["is_nsfw"],avatar_is_nsfw:["avatar_is_nsfw"]};
  for(const [key,fields] of Object.entries(mapping)){
    const normalize=key.endsWith("nsfw")?(v=>typeof v==="boolean"?v:null):key==="tags"?refTags:key.endsWith("At")?(recommendations?refNativeIso:refIso):refString;
    for(const snap of snapshots){
      const field=fields.find(k=>normalize(snap.row[k])!==null);
      if(field){out.metadata[key]={...refObservation(normalize(snap.row[field]),"archive-public-crawler",snap.at,field),nativeSource:snap.source};break;}
    }
  }
  for(const k of ["is_nsfw","avatar_is_nsfw","tags"]){
    const e=record.classificationEvidence?.[k],v=e?.value;
    if(e?.publicVerified===true&&REF_SOURCES.has(e.source)&&refIso(e.observedAt)&&
      (k==="tags"?refTags(v)!==null:typeof v==="boolean"))
      out.metadata[k]={...refObservation(v,"archive-public-crawler",e.observedAt,k),nativeSource:e.source};
  }
  const tagObs=out.metadata.tags;
  if(Array.isArray(tagObs.value))out.metadata.publicNsfwTag={...tagObs,value:tagObs.value.some(t=>t.trim().toLowerCase()==="nsfw")};
  // Metric rows preserve their own source and timestamps. Do not use
  // metrics.latest: imported values and missing source dates are ambiguous.
  const history=Array.isArray(record.metrics?.history)?record.metrics.history:[];
  const allowed=history.filter(x=>x && REF_SOURCES.has(x.source) && refIso(x.at) &&
    (x.source!=="character-api" || snapshots.some(s=>s.source==="character-api" && s.at===refIso(x.at)))).sort((a,b)=>refIso(a.at).localeCompare(refIso(b.at)));
  const points=[];
  for(const row of allowed){
    for(const [field,nativeField,normalize] of [["messageCount","num_messages",refCount],["ratingScoreRaw","rating_score",refNumber]]){
      const value=normalize(row[nativeField]);
      if(value===null)continue;
      out.metrics[field]={...refObservation(value,"archive-public-crawler",row.at,nativeField),nativeSource:row.source};
      points.push({observedAt:refIso(row.at),source:"archive-public-crawler",nativeSource:row.source,field,value});
    }
  }
  out.history={coverage:"partial",truncated:points.length>REF_HISTORY_LIMIT,observations:points.slice(-REF_HISTORY_LIMIT)};
  const lastPublic=refLatest([...publicEvents.map(x=>x.from),...snapshots.map(s=>s.at)]);
  const deletion=(record.availabilityHistory||[]).filter(x=>x?.status==="deleted"&&x.source==="character-api:repeated-404"&&refIso(x.from)).at(-1);
  const deleted=record.status?.current==="deleted" && deletion;
  out.availability={...refAvailability(),lastObservedStatus:deleted?"deleted":record.status?.current==="public"?"public":"unknown",
    lastObservedAt:deleted?refIso(deletion.from):lastPublic,source:"archive-public-crawler",historicallyPublic:true};
  out.archive={...out.archive,firstSeenAt:publicEvents.map(x=>refIso(x.from)).sort()[0]||null,
    lastSeenAt:lastPublic,standaloneRecordAvailable:true,
    metadataHistoryAvailable:null,metricHistoryAvailable:points.length>0?true:null};
  out.coverage.limitations.push("Standalone bot files only; discovery-shard-only records and ranking snapshots are not read.",
    "Crawler-source metadata only; unverified imports, merged lastKnown and definition fields are excluded.",
    "Metric history is sparse, change-only, and capped at 100 points; original record history is itself bounded.");
  return out;
}
function refBook(row,type,id,indexAt) {
  const out=refBase(type,id,row?"found":"no-public-evidence");
  if(!row)return out;
  const at=refIso(row.lastSeenAt);
  const source="archive-public-catalog";
  const mapping={name:["name",refString],description:["description",refString],
    creatorUsername:["creator",refString],creatorId:["creatorId",refString],
    tags:["tags",refTags],createdAt:["createdAt",refIso],updatedAt:["updatedAt",refIso]};
  for(const [key,[field,normalize]] of Object.entries(mapping)){
    const value=normalize(row[field]);
    const ambiguous=(key==="name" && value===id)||(key==="tags" && Array.isArray(value)&&!value.length)||
      (typeof row[field]==="string" && row[field]==="");
    out.metadata[key]=ambiguous?refObservation(null,source,at,field,"ambiguous"):refObservation(value,source,at,field);
  }
  if(row.classificationVersion===1){
    for(const k of ["is_nsfw","avatar_is_nsfw"]){const e=row.classificationEvidence?.[k];if(typeof e?.value==="boolean")out.metadata[k]=refObservation(e.value,e.source,e.observedAt,k);}
    if(typeof row.publicNsfwTag==="boolean")out.metadata.publicNsfwTag=refObservation(row.publicNsfwTag,row.publicTagsEvidence?.source,row.publicTagsEvidence?.observedAt,"tags");
  }
  out.metrics.messageCount=refObservation(null,null,null,null,"not-applicable");
  out.metrics.ratingScoreRaw=refObservation(null,null,null,null,"not-collected");
  out.availability={...refAvailability(),lastObservedStatus:row.status,
    lastObservedAt:row.status==="public"?at:refIso(row.statusSince),source,historicallyPublic:true};
  out.archive={...out.archive,firstSeenAt:refIso(row.firstSeenAt),lastSeenAt:at,
    lastChangeAt:refIso(row.lastChangeAt),indexGeneratedAt:refIso(indexAt)};
  out.coverage.limitations.push("Catalog projection only; fallback names, empty tags and descriptions can be ambiguous.",
    "No full book records or definitions are loaded. Book counts omitted because legacy summaries may default missing values to zero.");
  return out;
}
async function refReadJson(bucket,key,limit) {
  const object=await bucket.get(key);
  if(!object)return null;
  if(typeof object.size==="number" && object.size>limit)throw Error("stored-object-limit");
  if(!object.body)throw Error("missing-stream");
  // Detect gzip by content, not HTTP metadata (R2 stores compressed JSON).
  const reader=object.body.getReader();
  let first=await reader.read(), prefix=first.value || new Uint8Array(), ended=first.done;
  while(prefix.length<2 && !ended){
    const next=await reader.read();ended=next.done;
    const joined=new Uint8Array(prefix.length+(next.value?.length||0));joined.set(prefix);if(next.value)joined.set(next.value,prefix.length);prefix=joined;
  }
  let stored=prefix.length, sent=false;
  if(stored>limit){await reader.cancel();throw Error("stored-object-limit");}
  let stream=new ReadableStream({
    async pull(controller){
      if(!sent){sent=true;if(prefix.length)controller.enqueue(prefix);if(ended)controller.close();return;}
      const next=await reader.read();
      if(next.done){controller.close();return;}
      stored+=next.value.length;
      if(stored>limit){controller.error(Error("stored-object-limit"));await reader.cancel();return;}
      controller.enqueue(next.value);
    },
    cancel(reason){return reader.cancel(reason);}
  });
  if(prefix[0]===31 && prefix[1]===139)stream=stream.pipeThrough(new DecompressionStream("gzip"));
  const output=stream.getReader(), parts=[];let size=0;
  try{
    while(true){const {done,value}=await output.read();if(done)break;size+=value.length;
      if(size>limit)throw Error("decoded-object-limit");parts.push(value);}
  }catch(e){await output.cancel().catch(()=>{});throw e;}
  const bytes=new Uint8Array(size);let offset=0;
  for(const part of parts){bytes.set(part,offset);offset+=part.length;}
  return JSON.parse(new TextDecoder("utf-8",{fatal:true}).decode(bytes));
}
function refChargeRead(){
  const now=Date.now();
  if(now-refWindow>=60000){refWindow=now;refReads=0;}
  if(refReads>=30)return false;
  refReads++;return true;
}
async function refCatalog(env,type){
  const cached=REF_BOOK_CACHE.get(type);
  if(cached && cached.expires>Date.now())return cached;
  if(REF_PENDING.has("catalog:"+type))return REF_PENDING.get("catalog:"+type);
  if((REF_BOOK_FAILURES.get(type)||0)>Date.now())throw Error("catalog-unavailable");
  if(!refChargeRead())throw Error("reference-busy");
  const job=(async()=>{
    const key=type==="lorebook"?"lorebooks":"rulebooks";
    const index=await refReadJson(env.ARCHIVE_BUCKET,"indexes/"+key+".json",REF_CATALOG_LIMIT);
    if(index?.schemaVersion!==1 || !Array.isArray(index[key]) || index[key].length>50000 ||
      !refIso(index.generatedAt))throw Error("catalog-unavailable");
    const rows=new Map();
    for(const row of index[key]){
      if(!row || validArchiveBotId(row.id)!==row.id || !["public","not-public"].includes(row.status) || rows.has(row.id))throw Error("catalog-invalid");
      // Keep only bounded public metadata, not entire index rows.
      const projected={id:row.id,status:row.status};
      for(const k of ["name","description","creator","creatorId","tags","createdAt","updatedAt","firstSeenAt","lastSeenAt","lastChangeAt","statusSince","publicContentChangedAt","detailObservedAt","publishedAt"]){
        if(Object.hasOwn(row,k))projected[k]=k==="tags"?refTags(row[k]):
          typeof row[k]==="string" && row[k].length<=6000?row[k]:
          ["createdAt","publishedAt","updatedAt"].includes(k)&&refNativeIso(row[k])?row[k]:null;
      }
      if(row.nativeDateEvidence&&typeof row.nativeDateEvidence==="object"){
        projected.nativeDateEvidence={};
        for(const field of ["createdAt","publishedAt","updatedAt"]){
          const e=row.nativeDateEvidence[field];
          if(!e||typeof e!=="object")continue;
          const allowedSources=["typesense:lorebooks_public","archive-public-book-detail"];
          const allowedFields=[field,field.replace("At","_at")];
          projected.nativeDateEvidence[field]=allowedSources.includes(e.source)&&allowedFields.includes(e.nativeField)&&refIso(e.observedAt)?
            tsValue(refNativeIso(e.value),e.source,e.observedAt,"source-attributed",{nativeField:e.nativeField}):tsMissing();
        }
      }
      rows.set(row.id,projected);
    }
    const result={rows,generatedAt:index.generatedAt,expires:Date.now()+900000};
    // One catalog retained at a time, avoiding simultaneous large indexes.
    REF_BOOK_CACHE.clear();REF_BOOK_CACHE.set(type,result);return result;
  })();
  REF_PENDING.set("catalog:"+type,job);
  try{return await job;}catch(e){REF_BOOK_FAILURES.set(type,Date.now()+60000);throw e;}finally{REF_PENDING.delete("catalog:"+type);}
}
function refResponse(out,status,cacheSeconds=0){
  const body=JSON.stringify(refFinalize(out));
  if(new TextEncoder().encode(body).length>REF_RESPONSE_LIMIT)
    return json({ok:false,error:"reference_response_too_large"},503);
  return new Response(body,{status,headers:{"Content-Type":"application/json; charset=utf-8",
    "Cache-Control":cacheSeconds?"public, max-age="+cacheSeconds:"no-store",
    "X-Robots-Tag":"noindex, nofollow",...corsHeaders()}});
}
// Public timestamp projection, independent of exact reference-v1 response shape.
const TS_CONTRACT="archive-entity-timestamps-v1";
const TS_FIELDS=new Set(["name","title","description","greeting","tags","scenario","personality","persona","lorebooks","has_lorebooks"]);
const tsMissing=()=>({value:null,state:"unavailable",source:null,observedAt:null,confidence:"unknown"});
function tsValue(value,source,observedAt,confidence="source-attributed",extra={}){
  value=refIso(value);
  return value?{value,state:"observed",source,observedAt:refIso(observedAt),confidence,...extra}:tsMissing();
}
function tsBase(type,id){
  return {contract:TS_CONTRACT,schemaVersion:1,resource:{id,creationType:type},currentVerified:"unknown",
    nativeCreatedAt:tsMissing(),nativePublishedAt:tsMissing(),nativeUpdatedAt:tsMissing(),
    archiveFirstObservedAt:tsMissing(),archiveLastObservedAt:tsMissing(),archiveLastScannedAt:tsMissing(),
    archiveLastContentChangeAt:tsMissing(),latestAttachedLorebookUpdateAt:tsMissing(),
    latestAttachedLorebookContentChangeAt:tsMissing(),effectiveUpdatedAt:tsMissing(),
    effectiveUpdatedAtLowerBound:tsMissing(),effectiveContentChangeAt:tsMissing(),
    effectiveContentChangeAtLowerBound:tsMissing(),
    attachments:{coverage:"unknown",complete:false,observedAt:null,source:null,publicResolvedCount:0,unresolvedCount:null,lookupState:"not-collected"},
    semantics:{nativeUpdatedAt:"general-native-update-may-include-message-counter-activity",detectedChange:"archive-detection-not-native-edit-time",
      effectiveScope:"historical-evidence-only; no live verification",lowerBound:"historical direct evidence and observed public attachment dates no later than association observation; not a current guarantee"}};
}
function tsSnapshots(record,id,type="chatbot"){
  return Object.entries(record.current||{}).filter(([s,r])=>REF_SOURCES.has(s)&&r&&typeof r==="object"&&!Array.isArray(r)&&
    (type==="groupChat"?r.type==="META"&&r.visibility==="public":r.type!=="META")&&(!r.character_id||r.character_id===id)&&(r.visibility==null||r.visibility==="public")&&
    (s!=="character-api"||r.visibility==="public")&&refIso(record.sources?.[s]?.lastSeenAt))
    .map(([source,row])=>({source,row,at:refIso(record.sources[source].lastSeenAt)})).sort((a,b)=>b.at.localeCompare(a.at));
}
function tsNative(snapshots,keys,record,type,fieldName){
  const picks=[];
  for(const s of snapshots){
    const present=keys.filter(k=>s.row[k]!=null);
    if(!present.length)continue;
    const vals=present.map(k=>refNativeIso(s.row[k]));
    picks.push({s,value:vals.every(v=>v&&v===vals[0])?vals[0]:null,field:present[0]});
  }
  const e=record?.publicNativeDates?.[fieldName];
  if(e&&(e.entityType||"chatbot")===type&&REF_SOURCES.has(e.source)&&refIso(e.observedAt)&&keys.includes(e.nativeField))
    picks.push({s:{source:e.source,at:refIso(e.observedAt)},value:refNativeIso(e.value),field:e.nativeField});
  picks.sort((a,b)=>b.s.at.localeCompare(a.s.at));
  if(!picks.length||!picks[0].value||picks.some(p=>p.s.at===picks[0].s.at&&p.value!==picks[0].value))return tsMissing();
  const {s,value,field}=picks[0];return tsValue(value,s.source,s.at,"source-attributed",{nativeField:field});
}
function tsChange(record,snapshots,type="chatbot"){
  const c=record.publicContentChange;
  if((type==="groupChat"?c?.entityType==="groupChat":c?.entityType!=="groupChat")&&c?.method==="same-source-public-snapshot"&&REF_SOURCES.has(c.source)&&refIso(c.at)&&refIso(c.previousObservedAt)&&
    refIso(c.previousObservedAt)<refIso(c.at)&&Array.isArray(c.fields)&&c.fields.length&&c.fields.every(f=>TS_FIELDS.has(f)))
    return tsValue(c.at,c.source,c.at,"same-source-observed",{previousObservedAt:refIso(c.previousObservedAt),fields:c.fields});
  if(type==="groupChat")return tsMissing(); // no legacy group visibility provenance
  // Legacy cross-source history is not a confirmed edit. Compare only successive
  // attributed "to" observations for a field/source, not merged "from" values.
  const seen=new Map();let latest=null;
  for(const e of (Array.isArray(record.fieldHistory)?record.fieldHistory:[]).filter(e=>e&&refIso(e.at)).sort((a,b)=>refIso(a.at).localeCompare(refIso(b.at)))){
    if(!["name","title","description","tags"].includes(e.path)||!REF_SOURCES.has(e.source)||e.kind!=="value"||
      (e.source==="character-api"&&!snapshots.some(s=>s.source===e.source&&s.at===refIso(e.at)))||
      (!Array.isArray(e.to)&&typeof e.to!=="string"))continue;
    const k=e.source+":"+e.path,v=JSON.stringify(e.path==="tags"&&Array.isArray(e.to)&&e.to.every(x=>typeof x==="string")?[...new Set(e.to)].sort():e.to),prev=seen.get(k),at=refIso(e.at);
    if(prev&&prev.at<at&&prev.v!==v)latest=tsValue(at,e.source,at,"historical-comparison",{previousObservedAt:prev.at,fields:[e.path]});
    seen.set(k,{v,at});
  }
  return latest||tsMissing();
}
function tsBook(row,type,id,indexAt){
  const t=tsBase(type,id);
  if(!row||row.status!=="public")return t;
  for(const [dst,src] of [["nativeCreatedAt","createdAt"],["nativePublishedAt","publishedAt"],["nativeUpdatedAt","updatedAt"],["archiveFirstObservedAt","firstSeenAt"],["archiveLastObservedAt","lastSeenAt"],["archiveLastScannedAt","detailObservedAt"]])
    t[dst]=tsValue(dst.startsWith("native")?refNativeIso(row[src]):row[src],"archive-public-catalog",row.lastSeenAt,"catalog-observation",dst.startsWith("native")?{nativeField:src}:{});
  for(const [dst,src] of [["nativeCreatedAt","createdAt"],["nativePublishedAt","publishedAt"],["nativeUpdatedAt","updatedAt"]])
    if(row.nativeDateEvidence&&Object.hasOwn(row.nativeDateEvidence,src))t[dst]=row.nativeDateEvidence[src];
  // Legacy catalog lastChangeAt may include non-content changes: do not relabel.
  if(type==="lorebook")t.archiveLastContentChangeAt=tsValue(row.publicContentChangedAt,"archive-public-book-versions",row.publicContentChangedAt,"same-source-observed");
  t.attachments={coverage:"not-applicable",complete:true,observedAt:refIso(indexAt),source:"archive-public-catalog",publicResolvedCount:0,unresolvedCount:0,lookupState:"not-required"};
  t.effectiveUpdatedAt=t.nativeUpdatedAt;t.effectiveUpdatedAtLowerBound=t.nativeUpdatedAt;
  t.effectiveContentChangeAt=t.archiveLastContentChangeAt;t.effectiveContentChangeAtLowerBound=t.archiveLastContentChangeAt;
  return t;
}
async function tsBot(record,id,env,type="chatbot"){
  const t=tsBase(type,id);
  if(!record||record.id!==id||!verifiedArchivedPublic(record))return t;
  const snapshots=tsSnapshots(record,id,type);
  const events=(record.availabilityHistory||[]).filter(e=>e?.status==="public"&&REF_SOURCES.has(e.source)&&refIso(e.from));
  if(!events.length||!snapshots.length)return t;
  for(const [field,keys] of [["nativeCreatedAt",["createdAt","created_at"]],["nativePublishedAt",["publishedAt","published_at"]],["nativeUpdatedAt",["updatedAt","updated_at"]]])
    t[field]=tsNative(snapshots,keys,record,type,field==="nativeCreatedAt"?"createdAt":field==="nativePublishedAt"?"publishedAt":"nativeUpdatedAt");
  const first=events.slice().sort((a,b)=>refIso(a.from).localeCompare(refIso(b.from)))[0];
  t.archiveFirstObservedAt=tsValue(first.from,first.source,first.from,"archive-observation");
  const newest=snapshots[0];
  const last=refLatest([...events.map(e=>e.from),...snapshots.map(s=>s.at)]);
  t.archiveLastObservedAt=tsValue(last,"archive-public-crawler",last,"archive-observation");
  const scan=snapshots.filter(s=>s.source==="character-api")[0];
  if(scan)t.archiveLastScannedAt=tsValue(scan.at,scan.source,scan.at,"archive-observation");
  t.archiveLastContentChangeAt=tsChange(record,snapshots,type);
  t.effectiveUpdatedAtLowerBound=t.nativeUpdatedAt;
  t.effectiveContentChangeAtLowerBound=t.archiveLastContentChangeAt;
  if(!newest||record.status?.current!=="public")return t;
  const r=newest.row;
  if(r.has_lorebooks===false&&Array.isArray(r.lorebooks)&&r.lorebooks.length===0){
    t.attachments={coverage:"explicit-none-observed",complete:true,observedAt:newest.at,source:newest.source,publicResolvedCount:0,unresolvedCount:0,lookupState:"not-required"};
    t.effectiveUpdatedAt=t.nativeUpdatedAt;t.effectiveContentChangeAt=t.archiveLastContentChangeAt;return t;
  }
  if(!Array.isArray(r.lorebooks)||!r.lorebooks.length)return t;
  const ids=new Set();let unresolved=0;
  for(const item of r.lorebooks.slice(0,32)){
    const raw=typeof item==="string"?item:item?.lorebook_id??item?.lorebookId??(item?.type==null||item.type==="lorebook"?item?.id:null);
    if(typeof raw==="string"&&validArchiveBotId(raw)===raw)ids.add(raw);else unresolved++;
  }
  unresolved+=Math.max(0,r.lorebooks.length-32);
  t.attachments={coverage:"partial-historical",complete:false,observedAt:newest.at,source:newest.source,publicResolvedCount:0,unresolvedCount:unresolved+ids.size,lookupState:"unresolved"};
  if(!ids.size)return t;
  try{
    // One shared cached public catalog (including concurrent bulk requests).
    const cat=await refCatalog(env,"lorebook");
    t.attachments.lookupState="resolved-public-catalog";
    for(const bookId of ids){
      if(await isTakenDown(bookId))continue;
      const row=cat.rows.get(bookId);
      if(row?.status!=="public")continue;
      t.attachments.publicResolvedCount++;t.attachments.unresolvedCount--;
      const classification=row.classificationVersion===1?row.classificationEvidence?.is_nsfw:null;
      (t.attachments.classifications??=[]).push({id:bookId,is_nsfw:typeof classification?.value==="boolean"?classification.value:null,observedAt:refIso(classification?.observedAt),source:classification?.source??null});
      const dates=tsBook(row,"lorebook",bookId,cat.generatedAt),b=dates.nativeUpdatedAt,c=dates.archiveLastContentChangeAt;
      for(const [field,date] of [["effectiveUpdatedAtLowerBound",b],["effectiveContentChangeAtLowerBound",c]]){
        if(date.value&&date.value<=newest.at&&(!t[field].value||date.value>t[field].value))
          t[field]={...date,confidence:"historical-attachment-lower-bound",associationObservedAt:newest.at};
      }
      if(c.value&&(!t.latestAttachedLorebookContentChangeAt.value||c.value>t.latestAttachedLorebookContentChangeAt.value))
        t.latestAttachedLorebookContentChangeAt={...c,confidence:"historical-attachment-evidence"};
      if(b.value&&(!t.latestAttachedLorebookUpdateAt.value||b.value>t.latestAttachedLorebookUpdateAt.value))
        t.latestAttachedLorebookUpdateAt={...b,confidence:"historical-attachment-evidence"};
    }
  }catch(e){t.attachments.lookupState=e.message==="reference-busy"?"rate-limited":"temporarily-unavailable";}
  // A past association can establish only a historical bound, never current completeness.
  return t;
}

async function handleArchiveReference(request,env,type,rawId,{recommendations=false,timestamps=false}={}){
  const id=validArchiveBotId(rawId);
  if(await isTakenDown(id)) return new Response(null,{status:410,headers:{'Cache-Control':'no-store'}});
  const url=new URL(request.url);
  if(!id || !REF_TYPES.has(type) || url.search || rawId.toLowerCase()!==id)
    return json({ok:false,error:"invalid_reference"},400);
  if(type==="persona"||(type==="groupChat"&&!timestamps))return refResponse(refBase(type,id,"unsupported-type"),200);
  const cache=globalThis.caches?.default;
  // Separate projection cache key preserves the original reference-v1 exact shape.
  const key=new Request(new URL(recommendations?"/api/archive/recommendations/v1/internal-metadata-content2/"+id:timestamps?"/api/archive/timestamp-cache/v3/"+type+"/"+id:"/api/archive/reference-cache/v2/"+type+"/"+id,request.url).href);
  if(cache){try{const hit=await cache.match(key);if(hit)return hit;}catch{}}
  const pendingKey=(recommendations?"recommendation-content1:":timestamps?"timestamp-v2:":"reference:")+type+":"+id;
  if(REF_PENDING.has(pendingKey))return (await REF_PENDING.get(pendingKey)).clone();
  // Budget actual R2 reads, not cached catalog projections.
  const direct=type==="chatbot"||type==="groupChat";
  if(refActive>=2 || (direct&&!refChargeRead()))
    return new Response(JSON.stringify({ok:false,error:"reference_busy"}),{status:429,headers:{
      "Content-Type":"application/json","Cache-Control":"no-store","Retry-After":"60",...corsHeaders()}});
  refActive++;
  const job=(async()=>{
    try{
      let out;
      if(type==="chatbot"){
        const record=await refReadJson(env.ARCHIVE_BUCKET,"bots/"+id.slice(0,2)+"/"+id+".json",REF_RECORD_LIMIT);
        out=refBot(record,id,recommendations);
        if((recommendations||timestamps)&&out.result==="found"){
          out.timestamps=await tsBot(record,id,env);
          if(recommendations)for(const [key,field] of [["createdAt","nativeCreatedAt"],["publishedAt","nativePublishedAt"],["updatedAt","nativeUpdatedAt"]]){
            const e=out.timestamps[field];
            out.metadata[key]=e.value?{...refObservation(e.value,"archive-public-crawler",e.observedAt,e.nativeField),nativeSource:e.source}:refObservation();
          }
        }
      }else if(type==="groupChat"){
        const record=await refReadJson(env.ARCHIVE_BUCKET,"bots/"+id.slice(0,2)+"/"+id+".json",REF_RECORD_LIMIT);
        const found=record?.id===id&&record.status?.current==="public"&&verifiedArchivedPublic(record)&&tsSnapshots(record,id,type).length>0;
        out=refBase(type,id,found?"found":"no-public-evidence");
        if(found){out.timestamps=await tsBot(record,id,env,type);
          for(const k of ["is_nsfw","avatar_is_nsfw","tags"]){
            const s=tsSnapshots(record,id,type).find(s=>k==="tags"?refTags(s.row[k])!==null:typeof s.row[k]==="boolean");
            if(s)out.metadata[k]={...refObservation(s.row[k],"archive-public-crawler",s.at,k),nativeSource:s.source};
          }
          const t=out.metadata.tags;if(Array.isArray(t.value))out.metadata.publicNsfwTag={...t,value:t.value.some(x=>x.trim().toLowerCase()==="nsfw")};
        }
      }else{
        const cat=await refCatalog(env,type);const row=cat.rows.get(id);out=refBook(timestamps&&row?.status!=="public"?null:row,type,id,cat.generatedAt);
        if(timestamps&&out.result==="found")out.timestamps=tsBook(cat.rows.get(id),type,id,cat.generatedAt);
      }
      const partial=["rate-limited","temporarily-unavailable"].includes(out.timestamps?.attachments?.lookupState);
      const response=refResponse(out,out.result==="found"?200:404,out.result==="found"&&!partial?21600:300);
      if(cache && response.status!==503){try{await cache.put(key,response.clone());}catch{}}
      return response;
    }catch(e){
      if(e.message==="reference-busy")return new Response(JSON.stringify({ok:false,error:"reference_busy"}),{status:429,headers:{"Content-Type":"application/json","Cache-Control":"no-store","Retry-After":"60",...corsHeaders()}});
      return refResponse(refBase(type,id,"temporarily-unavailable"),503);
    }
  })();
  REF_PENDING.set(pendingKey,job);
  try{return (await job).clone();}finally{REF_PENDING.delete(pendingKey);refActive--;}
}

// QoL For You: public, generic candidate lookups; never send personal context.
const REC_CONTRACT = "archive-recommendations-v1";
const REC_PREFIX = "/api/archive/recommendations/v1";
const REC_STORAGE = "indexes/recommendations/v1/";
const REC_POOL_LIMIT = 150, REC_PAGE_LIMIT = 50, REC_BATCH_LIMIT = 20;
const REC_POOLS = new Set(["relevant","recent","lesser-known"]);
const REC_KINDS = new Set(["all","tag","keyword","theme","creator"]);
const REC_VOCAB = "https://data.spicychatarchive.drache.uk/indexes/collection-recommendations.json";
// Derived from data/public-classification-rules.json; tested for exact parity.
const REC_RULES = {"rulesVersion":1,"categories":[{"id":"wlw","labels":["WLW","GL","Lesbian","Yuri","Girls Love","Girls' Love","Girl's Love","Girl Love","Women Loving Women"]},{"id":"mlm","labels":["MLM","BL","Gay","Yaoi","Boys Love","Boys' Love","Boy's Love","Boy Love","Men Loving Men"]},{"id":"female-pov","labels":["FemalePOV","Female POV","Female-POV","FemPOV","Fem POV"]},{"id":"male-pov","labels":["MalePOV","Male POV","Male-POV"]},{"id":"any-pov","labels":["AnyPOV","Any POV","Any-POV"]},{"id":"fantasy","labels":["Fantasy"]},{"id":"supernatural","labels":["Supernatural"]},{"id":"mythical","labels":["Mythical","Mythological","Mythic"]},{"id":"vampire","labels":["Vampire","Vampires"]},{"id":"werewolf","labels":["Werewolf","Werewolves"]},{"id":"dragon","labels":["Dragon","Dragons"]},{"id":"demon","labels":["Demon","Demons"]},{"id":"elf","labels":["Elf","Elves"]},{"id":"fairy","labels":["Fairy","Fairies","Fae"]},{"id":"romantic","labels":["Romantic","Romance"]},{"id":"friend","labels":["Friend","Friends"]},{"id":"roommate","labels":["Roommate","Roommates"]},{"id":"partner","labels":["Partner","Married Partner"]},{"id":"rpg","labels":["RPG","Roleplay","Role Play"]},{"id":"multi-character","labels":["Multiple Characters","Multi Character","Multi-Character","MultiCharacter","Group Chat"]},{"id":"single-character","labels":["Single Character","Single-Character","SingleCharacter"]}],"exclusiveGroups":[["female-pov","male-pov","any-pov"],["single-character","multi-character"]]};
const QOL_CONTENT_RULES = {"version":1,"stopWords":["a","about","across","after","again","ai","akira","al","alex","all","almost","already","alternate","alternative","always","an","and","anna","another","any","anyone","anything","anywhere","are","around","as","at","auf","aus","avec","away","back","bad","be","been","before","bei","being","best","between","bot","both","boy","but","by","can","character","characters","chat","chatbot","che","com","como","con","could","da","dans","das","day","de","dei","dein","deine","del","della","delle","dem","den","der","des","di","did","die","do","does","dos","du","during","e","each","edit","ein","eine","einer","either","el","elena","ella","elle","ellos","em","emma","en","english","episode","er","eres","es","est","et","ethan","even","ever","every","everyone","everything","everywhere","female","for","from","für","generation","generator","girl","gli","good","had","has","have","he","hello","her","here","hers","herself","hey","hi","him","himself","his","how","i","ich","ihr","il","im","image","in","into","intro","introduction","is","ist","it","its","itself","jack","jake","james","jane","je","john","just","kai","kein","keine","la","las","last","le","lei","leo","les","liam","like","lily","lo","long","los","lucas","lui","luna","ma","male","man","many","maria","max","maybe","me","mein","meine","mes","meu","mia","michael","mine","minha","mit","mon","more","most","much","my","name","names","nao","neither","never","new","next","nicht","no","noah","nobody","non","not","nothing","nous","now","nsfw","não","o","oc","oder","of","official","old","olivia","on","one","only","or","original","os","our","ours","ourselves","out","over","para","part","pas","people","per","perhaps","person","please","por","pour","pov","que","qui","quite","rather","really","remake","remastered","request","requested","roleplay","rose","rp","ryan","sakura","sans","sara","sarah","scenario","sem","series","seu","sfw","she","should","sie","sin","since","sind","some","somehow","someone","something","somewhere","sono","sont","sophia","soy","still","story","su","sua","sur","sus","ta","tes","test","that","the","their","them","themselves","then","there","these","they","this","those","through","to","ton","tu","two","um","uma","un","una","und","under","une","unknown","uno","unofficial","until","updated","user","version","very","você","von","vous","want","was","we","welcome","were","what","when","where","while","who","why","will","wir","with","without","woman","would","y/n","yet","yn","yo","you","your","yours","yourself","yourselves","yuki","zu","а","в","для","до","за","и","из","или","к","как","мой","моя","на","не","но","он","она","они","от","по","с","твой","твоя","ты","у","что","это"],"negation":["kein","keine","never","nicht","no","non","not","não","pas","sans","sem","sin","without","не"],"definitionSizes":["small","medium","large","very-large","very_large","low","mid","high"],"scenarioThemes":{"first-meeting":["first meeting","first encounter","meet for the first time"],"childhood-friends":["childhood friend","childhood friends","friends since childhood"],"enemies-to-lovers":["enemies to lovers","enemies-to-lovers"],"friends-to-lovers":["friends to lovers","friends-to-lovers"],"arranged-marriage":["arranged marriage","marriage of convenience"],"roommates":["roommate","roommates","shared apartment"],"workplace":["workplace","coworker","coworkers","co-worker","office romance"],"school":["school","classmate","classmates","university","college"],"fantasy-adventure":["fantasy adventure","magic academy","adventurers guild","adventurer guild"],"mystery":["detective","murder mystery","mysterious disappearance"],"survival":["survival","post-apocalyptic","post apocalyptic"],"reunion":["reunion","reunited","meet again"],"found-family":["found family"],"rivals":["rival","rivals","rivalry"],"slow-burn":["slow burn","slow-burn"],"protective":["protective","overprotective"],"reserved":["reserved","aloof","quiet and reserved"],"outgoing":["outgoing","extroverted"],"shy":["shy","introverted"],"playful":["playful","mischievous"],"loyal":["loyal","devoted"]}};
const recNorm = v => typeof v==="string" ? v.normalize("NFKC").toLowerCase().replace(/’/g,"'").trim().replace(/\s+/g," ") : "";
const recCreatorNorm = v => typeof v==="string" ? v.trim().toLowerCase() : "";
const recFacetNorm = v => typeof v==="string" ? v.normalize("NFKC").toLowerCase().trim().replace(/\s+/g," ") : "";
const recCompiled = REC_RULES.categories.map(c=>({id:c.id, labels:c.labels.map(recNorm),
  patterns:c.labels.map(label=>new RegExp("(?<![\\p{L}\\p{N}_])"+recNorm(label).replace(/[.*+?^${}()|[\]\\]/g,"\\$&")+"(?![\\p{L}\\p{N}_])","u"))}));
const QOL_FIELDS=["name","title","description","greeting","scenario","personality"];
const qolStop=new Set(QOL_CONTENT_RULES.stopWords),qolNeg=new Set(QOL_CONTENT_RULES.negation);
const qolThemes=[...recCompiled,...Object.entries(QOL_CONTENT_RULES.scenarioThemes).map(([id,labels])=>({id,patterns:labels.map(label=>new RegExp("(?<![\\p{L}\\p{N}_])"+recNorm(label).replace(/[.*+?^${}()|[\]\\]/g,"\\$&")+"(?![\\p{L}\\p{N}_])","u"))}))];
function qolTitleTerms(value){
  if(typeof value!=="string")return [];
  const text=value.slice(0,400).normalize("NFKC").toLowerCase().replace(/https?:\/\/\S+|www\.\S+|\{\{[^}]{0,120}\}\}|[\p{L}\p{N}_.+-]+@[\p{L}\p{N}_.-]+\.[a-z]{2,}/giu," / ");
  const groups=[];let group=[],end=0,count=0;
  for(const m of text.matchAll(/\p{L}+/gu)){
    if(group.length&&!/^[\s\u002d\u2010-\u2015]+$/.test(text.slice(end,m.index))){groups.push(group);group=[];}
    if(m[0].length>32||/[\u3040-\u30ff\u3400-\u9fff\u0e00-\u0e7f\uac00-\ud7af]/u.test(m[0])){if(group.length)groups.push(group);group=[];}
    else{group.push(m[0]);count++;}
    end=m.index+m[0].length;if(count>=48)break;
  }
  if(group.length)groups.push(group);
  const terms=new Set();
  for(const g of groups)for(let i=0;i<g.length;i++){
    if(qolStop.has(g[i])||g[i].length<2||g.slice(Math.max(0,i-2),i).some(v=>qolNeg.has(v)))continue;
    for(let n=1;n<=3;n++){
      const part=g.slice(i,i+n);
      if(part.length!==n||qolStop.has(part.at(-1))||part.at(-1).length<2||part.some(v=>qolNeg.has(v))||n===1&&g[i].length<3)continue;
      terms.add(part.join(" "));
    }
  }
  return [...terms].sort((a,b)=>a.split(" ").length-b.split(" ").length||(a<b?-1:a>b?1:0)).slice(0,48);
}
function qolObservation(value,snap,field){return {...refObservation(value,snap.source,snap.at,field),confidence:value===null?"unknown":"source-attributed"};}
function qolContent(row,snap,texts){
  const fields={};
  for(const field of QOL_FIELDS){
    const sourceField=field==="personality"&&!Object.hasOwn(texts,field)&&Object.hasOwn(texts,"persona")?"persona":field;
    const v=texts[sourceField];
    fields[field]={state:v?"observed":(["scenario","personality"].includes(field)&&row.definition_visible!==true?"not-publicly-visible":"unavailable"),
      source:v?snap.source:null,observedAt:v?snap.at:null,nativeField:v?sourceField:null,
      publicContent:!!v,confidence:v?"lexical-candidate":null,themes:v?[...new Set(qolThemes.filter(c=>c.patterns.some(p=>p.test(v))).map(c=>c.id))].sort():[]};
  }
  const titleTerms=Object.hasOwn(texts,"title")?qolTitleTerms(row.title):[];
  const size=recFacetNorm(row.definition_size_category);
  return {version:1,fields,titleKeywords:titleTerms.filter(v=>!v.includes(" ")),titlePhrases:titleTerms.filter(v=>v.includes(" ")),
    definitionVisible:qolObservation(typeof row.definition_visible==="boolean"?row.definition_visible:null,snap,"definition_visible"),
    definitionSizeCategory:qolObservation(QOL_CONTENT_RULES.definitionSizes.includes(size)?size:null,snap,"definition_size_category"),
    tokenCount:qolObservation(refCount(row.token_count),snap,"token_count"),
    imageGeneration:{...qolObservation(typeof row.image_generation_enabled==="boolean"?row.image_generation_enabled:null,snap,"image_generation_enabled"),rankingSignal:false}};
}
function recClassification(snapshots) {
  const snap=snapshots.find(s=>s.at);
  if(!snap)return null;
  const row=snap.row, fields=["name","title","description","greeting"];
  if(row.definition_visible===true)fields.push("personality","persona","scenario");
  const texts=Object.fromEntries(fields.filter(k=>typeof row[k]==="string"&&row[k].length<=16000).map(k=>[k,recNorm(row[k])]));
  const tags=(refTags(row.tags)||[]).map(recNorm);
  const categories=[];
  for(const c of recCompiled){
    const explicit=tags.some(t=>c.labels.includes(t));
    const matches=Object.entries(texts).filter(([,v])=>c.patterns.some(p=>p.test(v))).map(([k])=>k);
    if(explicit||matches.length)categories.push({id:c.id,confidence:explicit?"explicit-tag":"text-candidate",
      evidenceFields:[...(explicit?["tags"]:[]),...matches]});
  }
  const ids=new Set(categories.map(c=>c.id));
  return {rulesVersion:REC_RULES.rulesVersion,source:snap.source,observedAt:snap.at,
    inspectedFields:[...(refTags(row.tags)!==null?["tags"]:[]),...Object.keys(texts)],categories,contentMatching:qolContent(row,snap,texts),
    potentialConflicts:REC_RULES.exclusiveGroups.filter(g=>g.filter(k=>ids.has(k)).length>1),
    metrics:{messageCount:refObservation(refCount(row.num_messages),"archive-public-crawler",snap.at,"num_messages"),
      ratingScoreRaw:refObservation(refNumber(row.rating_score),"archive-public-crawler",snap.at,"rating_score"),
      ratingCount:refObservation(refCount(row.rating_count),"archive-public-crawler",snap.at,"rating_count")}};
}
function recBucket(key,mask=63){
  let h=2166136261;
  for(const b of new TextEncoder().encode(key))h=Math.imul(h^b,16777619)>>>0;
  return (h&mask).toString(16).padStart(2,"0");
}
function recBody(data,status=200,age=0){
  return new Response(JSON.stringify({schemaVersion:1,contract:REC_CONTRACT,...data}),{
    status,headers:{"Content-Type":"application/json; charset=utf-8","Cache-Control":age?"public, max-age="+age:"no-store",
      ...(status===429?{"Retry-After":"60"}:{}),...corsHeaders(),"X-Robots-Tag":"noindex, nofollow"}});
}
function recParams(url,allowed){
  return [...url.searchParams.keys()].every(k=>allowed.includes(k)&&url.searchParams.getAll(k).length===1);
}
let recActive=0,recWindow=0,recReads=0;
async function recRead(env,key,limit){
  // Cache only the bounded immutable-per-snapshot candidate index objects,
  // not large creator shards or personalized request URLs.
  const cache=(key.startsWith(REC_STORAGE)||key.startsWith(EXP_PREFIX))?globalThis.caches?.default:null;
  const cacheKey=new Request("https://archive-recommendation-cache.spicychatarchive.invalid/"+key);
  if(cache){try{const hit=await cache.match(cacheKey);if(hit)return await hit.json();}catch{}}
  const now=Date.now();
  if(now-recWindow>=60000){recWindow=now;recReads=0;}
  if(recActive>=2||recReads>=24)throw Error("busy");
  recReads++;recActive++;
  try{
    const result=await refReadJson(env.ARCHIVE_BUCKET,key,limit);
    if(cache&&result){try{await cache.put(cacheKey,new Response(JSON.stringify(result),{
      headers:{"Content-Type":"application/json","Cache-Control":"public, max-age=300"}}));}catch{}}
    return result;
  }finally{recActive--;}
}
async function recManifest(env){
  const m=await recRead(env,REC_STORAGE+"manifest.json",64*1024);
  if(m?.schemaVersion!==1||m.contract!==REC_CONTRACT||m.shards!==64||m.poolLimit!==REC_POOL_LIMIT||!refIso(m.snapshot))throw Error("unavailable");
  return m;
}
async function recDigest(value){
  const bytes=await crypto.subtle.digest("SHA-256",new TextEncoder().encode(value));
  return Array.from(new Uint8Array(bytes),v=>v.toString(16).padStart(2,"0")).join("");
}
async function recRefreshBody(request,data){
  // A weak validator covers semantic results, excluding the changing servedAt.
  // Never return 304 for retryable partial results, including attachment errors.
  const retryable=data.results.some(r=>["rate-limited","temporarily-unavailable"].includes(r.result)||
    ["rate-limited","temporarily-unavailable"].includes(r.timestamps?.attachments?.lookupState));
  if(retryable)return recBody({...data,complete:false});
  const etag='W/"'+await recDigest(JSON.stringify(data.results))+'"';
  const response=recBody(data,200,300);
  response.headers.set("ETag",etag);
  const match=request.headers.get("If-None-Match");
  if(match&&match.length<=1024&&match.split(",").some(v=>v.trim()===etag))
    return new Response(null,{status:304,headers:response.headers});
  return response;
}
async function recBulk(request,env,url){
  if(!recParams(url,["ids"])||!url.searchParams.has("ids"))return recBody({ok:false,error:"invalid_ids"},400);
  const ids=url.searchParams.get("ids").split(",");
  if(!ids.length||ids.length>REC_BATCH_LIMIT||new Set(ids).size!==ids.length||ids.some(id=>!id||validArchiveBotId(id)!==id))
    return recBody({ok:false,error:"invalid_ids",maxIds:REC_BATCH_LIMIT},400);
  const results=[];
  // Reuse reference cache infrastructure and shared two-flight/30-per-minute budget.
  // Bulk projection cache entries are separate from the exact v1 response.
  for(let i=0;i<ids.length;i+=2){
    const batch=await Promise.all(ids.slice(i,i+2).map(async id=>{
      const response=await handleArchiveReference(new Request(new URL("/api/archive/reference/chatbot/"+id,url)),env,"chatbot",id,{recommendations:true});
      if(response.status===410)return {id,result:"suppressed"};
      if(response.status===429)return {id,result:"rate-limited",retryAfter:60};
      if(response.status===503)return {id,result:"temporarily-unavailable"};
      if(response.status===404)return {id,result:"no-public-evidence"};
      if(response.status!==200)return {id,result:"temporarily-unavailable"};
      const data=await response.json();
      if(data.resource?.id!==id||data.result!=="found")return {id,result:"temporarily-unavailable"};
      return {id,result:"found",metadata:data.metadata,metrics:data.metrics,availability:data.availability,
        archive:data.archive,coverage:data.coverage,classification:data.recommendationClassification||null,timestamps:data.timestamps||tsBase("chatbot",id)};
    }));
    results.push(...batch);
  }
  return recRefreshBody(request,{ok:true,servedAt:new Date().toISOString(),results,complete:results.every(r=>!["rate-limited","temporarily-unavailable"].includes(r.result))});
}
async function recTimestamps(request,env,url){
  if(!recParams(url,["ids","type"])||!url.searchParams.has("ids"))return recBody({ok:false,error:"invalid_ids"},400);
  const ids=url.searchParams.get("ids").split(","),type=url.searchParams.get("type")||"chatbot";
  if(!REF_TYPES.has(type)||!ids.length||ids.length>20||new Set(ids).size!==ids.length||ids.some(id=>validArchiveBotId(id)!==id||!id))return recBody({ok:false,error:"invalid_ids"},400);
  const results=[];
  for(let i=0;i<ids.length;i+=2)results.push(...await Promise.all(ids.slice(i,i+2).map(async id=>{
    if(type==="persona")return {id,result:"unsupported-type",timestamps:tsBase(type,id)};
    const response=await handleArchiveReference(new Request(new URL("/api/archive/reference/"+type+"/"+id,url)),env,type,id,{recommendations:type==="chatbot",timestamps:true});
    if(response.status===410)return {id,result:"suppressed"};
    if(response.status===429)return {id,result:"rate-limited",retryAfter:60};
    if(response.status===503)return {id,result:"temporarily-unavailable"};
    if(response.status===404)return {id,result:"no-public-evidence",timestamps:tsBase(type,id)};
    const data=await response.json();
    return {id,result:data.result,timestamps:data.timestamps||tsBase(type,id)};
  })));
  return recRefreshBody(request,{ok:true,timestampContract:TS_CONTRACT,results,complete:results.every(r=>!["rate-limited","temporarily-unavailable"].includes(r.result))});
}
async function recCreator(env,key,pool){
  // Use the existing creator shard, never return or download the complete shard to QoL.
  const payload=await recRead(env,"indexes/creators/"+recBucket(key,255)+".json",32*1024*1024);
  if(payload?.schemaVersion!==3||!refIso(payload.generatedAt)||!payload.creators)throw Error("unavailable");
  const creator=Object.hasOwn(payload.creators,key)?payload.creators[key]:null;
  const bots=creator?.bots||{};
  if(Object.keys(bots).length>50000)throw Error("unavailable");
  const rows=[];let eligible=0,metricCount=0,messageSum=0;
  for(const [id,row] of Object.entries(bots)){
    const p=row?.recommendationPublic;
    if(validArchiveBotId(id)!==id||row.status!=="public"||p?.schemaVersion!==1||
       recCreatorNorm(p.creator)!==key||!refIso(p.observedAt))continue;
    eligible++;
    const messages=refCount(p.messages);
    if(messages!==null){metricCount++;messageSum+=messages;}
    const recent=refIso(p.publishedAt)||refIso(p.createdAt);
    if(pool==="recent"&&!recent||pool==="lesser-known"&&messages===null)continue;
    rows.push({id,recent,messages});
  }
  rows.sort(pool==="recent"?(a,b)=>b.recent.localeCompare(a.recent)||a.id.localeCompare(b.id):
    pool==="lesser-known"?(a,b)=>a.messages-b.messages||a.id.localeCompare(b.id):
    (a,b)=>recBucket(b.id,0xffffffff).localeCompare(recBucket(a.id,0xffffffff))||a.id.localeCompare(b.id));
  return {snapshot:payload.generatedAt,matchedIndexed:eligible,ids:rows.slice(0,REC_POOL_LIMIT).map(r=>r.id),
    creatorStats:{eligiblePublicRows:eligible,portfolioRows:Object.keys(bots).length,messageCountObservedRows:metricCount,
      sumObservedMessages:Number.isSafeInteger(messageSum)?messageSum:null,scope:"partial-source-dated-public-archive"}};
}
async function recCandidates(env,url){
  if(!recParams(url,["kind","key","pool","limit","offset","snapshot"]))return recBody({ok:false,error:"invalid_query"},400);
  const kind=url.searchParams.get("kind"),key=(kind==="creator"?recCreatorNorm:recFacetNorm)(url.searchParams.get("key")),pool=url.searchParams.get("pool")||"relevant";
  const rawLimit=url.searchParams.get("limit")??"50",rawOffset=url.searchParams.get("offset")??"0";
  const limit=Number(rawLimit),offset=Number(rawOffset),snapshot=url.searchParams.get("snapshot");
  if(!REC_KINDS.has(kind)||!REC_POOLS.has(pool)||!key||key.length>120||/[\u0000-\u001f]/.test(key)||
    (kind==="all"&&key!=="all")||!/^\d{1,3}$/.test(rawLimit)||!/^\d{1,3}$/.test(rawOffset)||
    limit<1||limit>REC_PAGE_LIMIT||offset>=REC_POOL_LIMIT||(offset>0&&!refIso(snapshot))||
    (snapshot&&!refIso(snapshot)))return recBody({ok:false,error:"invalid_query"},400);
  let data,coverage;
  if(kind==="creator"){data=await recCreator(env,key,pool);coverage={incremental:true};}
  else{
    const m=await recManifest(env),facet=kind+":"+key;
    if(snapshot&&snapshot!==m.snapshot)return recBody({ok:false,error:"snapshot_changed",snapshot:m.snapshot},409);
    const shard=await recRead(env,REC_STORAGE+recBucket(facet)+".json",2*1024*1024);
    if(shard?.schemaVersion!==1||shard.contract!==REC_CONTRACT||shard.snapshot!==m.snapshot||!shard.facets)throw Error("unavailable");
    const entry=Object.hasOwn(shard.facets,facet)?shard.facets[facet]:null;
    data={snapshot:m.snapshot,matchedIndexed:entry?.matchedIndexed||0,ids:entry?.pools?.[pool]||[]};
    coverage={...m.coverage,facetAvailable:!!entry};
  }
  if(snapshot&&snapshot!==data.snapshot)return recBody({ok:false,error:"snapshot_changed",snapshot:data.snapshot},409);
  if(!Array.isArray(data.ids)||data.ids.length>REC_POOL_LIMIT||data.ids.some(id=>validArchiveBotId(id)!==id))throw Error("unavailable");
  const ids=[];
  for(const id of data.ids.slice(offset,offset+limit))if(!(await isTakenDown(id)))ids.push(id);
  return recBody({ok:true,kind,key,pool,snapshot:data.snapshot,coverage,matchedIndexed:data.matchedIndexed,
    poolSize:data.ids.length,ids,nextOffset:offset+limit<data.ids.length?offset+limit:null,
    currentVerified:"unknown",...(data.creatorStats?{creatorStats:data.creatorStats}:{})},200,3600);
}
const EXP_PREFIX="indexes/recommendations/expanded/v1/",EXP_CONTRACT="archive-expanded-candidates-v1";
const EXP_KINDS=new Set(["all","tag","tag-pair","keyword","theme","fandom","language","creator","topic","title-topic",...QOL_FIELDS.map(f=>f+"-theme")]);
const EXP_DATES={ "recent":"recentAt","recently-effective-updated":"effectiveUpdatedAt","recently-effective-changed":"effectiveContentChangeAt","recently-effective-updated-lower-bound":"effectiveUpdatedAtLowerBound","recently-effective-changed-lower-bound":"effectiveContentChangeAtLowerBound","recently-created":"createdAt","recently-published":"publishedAt","recently-updated":"nativeUpdatedAt",
  "recently-changed":"contentChangedAt","older":"createdAt","refreshed":"observedAt" };
const EXP_POOLS=new Set(["relevant","lesser-known",...Object.keys(EXP_DATES)]);
async function expManifest(env){
  const m=await recRead(env,EXP_PREFIX+"manifest.json",64*1024);
  if(m?.schemaVersion!==1||m.contract!==EXP_CONTRACT||m.shards!==64||m.poolLimit!==600||!refIso(m.snapshot))throw Error("unavailable");
  if(!Array.isArray(m.pools)||!m.pools.every(p=>EXP_POOLS.has(p))||!Array.isArray(m.kinds)||!m.kinds.every(k=>EXP_KINDS.has(k)))throw Error("unavailable");
  if(!m.datePools||m.pools.some(p=>Object.hasOwn(EXP_DATES,p)&&m.datePools[p]!==EXP_DATES[p]))throw Error("unavailable");
  return m;
}
function expDate(v){
  if(!v)return null;
  if(/^\d{4}-\d{2}-\d{2}$/.test(v)){
    const date=refIso(v+"T00:00:00Z");
    return date?.slice(0,10)===v?date:null;
  }
  return refIso(v);
}
function expProjectionDate(p,pool){
  if(pool==="recent")return refIso(p.publishedAt)||refIso(p.createdAt);
  const effective=pool.startsWith("recently-effective-");
  if(!effective)return refIso(p[EXP_DATES[pool]]);
  const change=pool.includes("changed"),direct=refIso(p[change?"contentChangedAt":"nativeUpdatedAt"]);
  const evidence=p.attachmentEvidence;
  if(!pool.endsWith("-lower-bound"))return evidence?.coverage==="explicit-none-observed"?direct:null;
  const bound=evidence?.coverage==="partial-historical"?refIso(evidence[change?"publicChangeBound":"publicUpdateBound"]):null;
  return refLatest([direct,bound&&bound<=refIso(p.observedAt)?bound:null]);
}
function expFilterMatches(meta,filters){
  if(!filters)return true;
  const tags=meta?.[0],size=meta?.[1];
  const effective=typeof meta?.[2]==="boolean"?meta[2]:null;
  if(filters.effectiveNsfw && effective!==({true:true,false:false,unknown:null}[filters.effectiveNsfw]))return false;
  if((filters.includeTags.length||filters.excludeTags.length)&&(!Array.isArray(tags)||!filters.includeTags.every(t=>tags.includes(t))||filters.excludeTags.some(t=>tags.includes(t))))return false;
  return !filters.definitionSizes.length||filters.definitionSizes.includes(size);
}
function expFilters(url,m){
  const params=["includeTags","excludeTags","definitionSizes"];
  if(!params.some(k=>url.searchParams.has(k))&&!url.searchParams.has("effectiveNsfw"))return null;
  const spec=m.contentMatching?.filters;
  if(m.contentMatching?.version!==1||!spec)throw Error("unsupported_filter");
  const result={};
  for(const name of params){
    const raw=url.searchParams.get(name),allowed=name==="definitionSizes"?spec.definitionSizesAvailable:spec.tagVocabulary;
    const max=name==="definitionSizes"?5:12;
    if(raw===null){result[name]=[];continue;}
    const values=raw.split(",").map(recFacetNorm);
    if(raw.length>1500||values.length>max||!Array.isArray(allowed)||values.some(v=>!v||!allowed.includes(v))||new Set(values).size!==values.length)throw Error("invalid_filter");
    result[name]=values.sort();
  }
  const effective=url.searchParams.get("effectiveNsfw");
  if(effective!==null&&!(["true","false","unknown"].includes(effective)))throw Error("invalid_filter");
  if(effective!==null && spec.effectiveNsfw!=="true|false|unknown")throw Error("unsupported_filter");
  if(effective!==null)result.effectiveNsfw=effective;
  if(result.includeTags.some(t=>result.excludeTags.includes(t)))throw Error("invalid_filter");
  return result;
}
async function expCreator(env,key,pool,limit,offset,snapshot,from,to,m,filters){
  const payload=await recRead(env,"indexes/creators/"+recBucket(key,255)+".json",32*1024*1024);
  if(payload?.schemaVersion!==3||!refIso(payload.generatedAt)||!payload.creators)throw Error("unavailable");
  if(snapshot&&snapshot!==payload.generatedAt)return recBody({ok:false,error:"snapshot_changed",snapshot:payload.generatedAt},409);
  const creator=Object.hasOwn(payload.creators,key)?payload.creators[key]:null,bots=creator?.bots||{};
  if(Object.keys(bots).length>50000)throw Error("unavailable");
  const rows=[];let matched=0;
  for(const [id,row] of Object.entries(bots)){
    const p=row?.recommendationPublic;
    if(validArchiveBotId(id)!==id||row.status!=="public"||p?.schemaVersion!==1||!REF_SOURCES.has(p.source)||
      recCreatorNorm(p.creator)!==key||!refIso(p.observedAt))continue;
    matched++;
    if(!expFilterMatches(p.filterEvidence?[p.filterEvidence.tags,p.filterEvidence.definitionSize,p.filterEvidence.effectiveNsfw]:null,filters))continue;
    const date=expProjectionDate(p,pool),messages=refCount(p.messages);
    if(Object.hasOwn(EXP_DATES,pool)&&!date||pool==="lesser-known"&&messages===null||from&&date<from||to&&date>=to)continue;
    rows.push({id,date,messages,rank:recBucket(payload.generatedAt.slice(0,10)+id,0xffffffff)});
  }
  rows.sort(pool==="lesser-known"?(a,b)=>a.messages-b.messages||a.id.localeCompare(b.id):
    Object.hasOwn(EXP_DATES,pool)?(a,b)=>(pool==="older"?a.date.localeCompare(b.date):b.date.localeCompare(a.date))||a.id.localeCompare(b.id):
    (a,b)=>b.rank.localeCompare(a.rank)||a.id.localeCompare(b.id));
  const bounded=rows.slice(0,600),ids=[];
  for(const r of bounded.slice(offset,offset+limit))if(!(await isTakenDown(r.id)))ids.push(r.id);
  return recBody({ok:true,expandedContract:EXP_CONTRACT,kind:"creator",key,pool,snapshot:payload.generatedAt,
    coverage:{...m.coverage,facetAvailable:!!creator,boundedSample:true,rangeScope:"creator-index"},matchedIndexed:matched,
    poolSize:bounded.length,ids,nextOffset:offset+limit<bounded.length?offset+limit:null,dateField:EXP_DATES[pool]||null,from,to,...(filters?{filters}:{}),currentVerified:"unknown"},200,3600);
}
async function expCandidates(env,url){
  if(!recParams(url,["kind","key","pool","limit","offset","snapshot","from","to","includeTags","excludeTags","definitionSizes","effectiveNsfw"]))return recBody({ok:false,error:"invalid_query"},400);
  const kind=url.searchParams.get("kind"),pool=url.searchParams.get("pool")||"relevant";
  let key=(kind==="creator"?recCreatorNorm:recFacetNorm)(url.searchParams.get("key"));
  const limitRaw=url.searchParams.get("limit")??"50",offsetRaw=url.searchParams.get("offset")??"0";
  const limit=Number(limitRaw),offset=Number(offsetRaw),snapshot=url.searchParams.get("snapshot");
  const fromRaw=url.searchParams.get("from"),toRaw=url.searchParams.get("to"),from=expDate(fromRaw),to=expDate(toRaw);
  if(kind==="tag-pair")key=key.split("+").map(x=>x.trim()).sort().join("+");
  if(!EXP_KINDS.has(kind)||!EXP_POOLS.has(pool)||!key||key.length>120||/[\u0000-\u001f]/.test(key)||
    (kind==="all"&&key!=="all")||(kind==="tag-pair"&&key.split("+").length!==2)||
    !/^\d{1,3}$/.test(limitRaw)||!/^\d{1,3}$/.test(offsetRaw)||limit<1||limit>50||offset>=600||
    (offset>0&&!snapshot)||(snapshot&&!refIso(snapshot))||((fromRaw!==null||toRaw!==null)&&!Object.hasOwn(EXP_DATES,pool))||
    (fromRaw!==null&&!from)||(toRaw!==null&&!to)||(from&&to&&from>=to))return recBody({ok:false,error:"invalid_query"},400);
  const m=await expManifest(env);
  if(!m.kinds.includes(kind)||!m.pools.includes(pool))return recBody({ok:false,error:"unsupported_pool_or_kind"},400);
  let filters;try{filters=expFilters(url,m);}catch(e){return recBody({ok:false,error:e.message},400);}
  if(kind==="creator")return await expCreator(env,key,pool,limit,offset,snapshot,from,to,m,filters);
  if(snapshot&&snapshot!==m.snapshot)return recBody({ok:false,error:"snapshot_changed",snapshot:m.snapshot},409);
  const facet=kind+":"+(["topic","title-topic"].includes(kind)?(await recDigest(key)).slice(0,16):key);
  const shard=await recRead(env,EXP_PREFIX+recBucket(facet)+".json",4*1024*1024);
  if(shard?.schemaVersion!==1||shard.contract!==EXP_CONTRACT||shard.snapshot!==m.snapshot||!shard.facets)throw Error("unavailable");
  const entry=Object.hasOwn(shard.facets,facet)?shard.facets[facet]:null;
  const rows=entry?.pools?.[pool]||[];
  if(!Array.isArray(rows)||rows.length>600||rows.some(r=>!Array.isArray(r)||r.length!==2||validArchiveBotId(r[0])!==r[0]||(Object.hasOwn(EXP_DATES,pool)&&!refIso(r[1]))))throw Error("unavailable");
  const eligible=rows.filter(r=>(!from||refIso(r[1])>=from)&&(!to||refIso(r[1])<to)&&expFilterMatches(shard.filterMeta?.[r[0]],filters));
  if(new Set(rows.map(r=>r[0])).size!==rows.length)throw Error("unavailable");
  const ids=[];for(const [id] of eligible.slice(offset,offset+limit))if(!(await isTakenDown(id)))ids.push(id);
  return recBody({ok:true,expandedContract:EXP_CONTRACT,kind,key,pool,snapshot:m.snapshot,coverage:{...m.coverage,facetAvailable:!!entry,
    boundedSample:true,rangeScope:"sample-only"},matchedIndexed:entry?.matchedIndexed||0,poolSize:eligible.length,
    ids,nextOffset:offset+limit<eligible.length?offset+limit:null,dateField:EXP_DATES[pool]||null,from,to,...(filters?{filters}:{}),currentVerified:"unknown"},200,3600);
}

async function handleRecommendations(request,env,url){
  if(request.method!=="GET")return recBody({ok:false,error:"method_not_allowed"},405);
  try{
    if(url.pathname===REC_PREFIX+"/metadata")return await recBulk(request,env,url);
    if(url.pathname===REC_PREFIX+"/timestamps")return await recTimestamps(request,env,url);
    if(url.pathname===REC_PREFIX+"/expanded-candidates")return await expCandidates(env,url);
    if(url.pathname===REC_PREFIX+"/candidates")return await recCandidates(env,url);
    if(url.pathname===REC_PREFIX+"/manifest"&&!url.search){
      let candidateIndex;
      try{candidateIndex={status:"available",...await recManifest(env)};}
      catch(e){candidateIndex={status:e.message==="busy"?"rate-limited":"temporarily-unavailable"};}
      let expandedIndex;
      try{expandedIndex={status:"available",...await expManifest(env)};}
      catch(e){expandedIndex={status:e.message==="busy"?"rate-limited":"temporarily-unavailable",contract:EXP_CONTRACT};}
      return recBody({ok:true,candidateIndex,expandedIndex,limits:{metadataIds:REC_BATCH_LIMIT,pageSize:REC_PAGE_LIMIT,poolSize:REC_POOL_LIMIT},
        endpoints:{metadata:REC_PREFIX+"/metadata",candidates:REC_PREFIX+"/candidates",vocabulary:REC_VOCAB,timestamps:REC_PREFIX+"/timestamps",expandedCandidates:REC_PREFIX+"/expanded-candidates"},
        contentMatching:{version:1,metadataFields:QOL_FIELDS,classification:"lexical-candidate",imageGenerationRanking:false,filters:"manifest-expandedIndex.contentMatching",rules:"https://spicychatarchive.drache.uk/data/qol-content-rules.json"},
        timestampContract:TS_CONTRACT,timestampCapabilities:{types:{chatbot:"archived-public",lorebook:"public-catalog",rulebook:"public-catalog",
          groupChat:"archived-explicit-public-META-only",persona:"unsupported"},groupCatalogIndexed:false,attachmentLimit:32,
          nativeDateEncoding:["ISO-8601","unix-milliseconds"],conditionalRefresh:"ETag",attachmentLookup:"shared-public-catalog"},
        expandedLimits:{pageSize:50,poolSize:600,dateFilters:"half-open-sample-only"},
        resources:{classificationRules:"https://spicychatarchive.drache.uk/data/public-classification-rules.json",
          languagePalette:"https://spicychatarchive.drache.uk/data/language-palette.json",
          statisticsDirectory:"https://spicychatarchive.drache.uk/data/statistics-directory.json"},
        privacy:"generic public queries only; personal preferences stay local",ratingScale:"unverified"},200,300);
    }
    if(url.pathname===REC_PREFIX+"/vocabulary"&&!url.search)
      return new Response(null,{status:302,headers:{Location:REC_VOCAB,"Cache-Control":"public, max-age=3600",...corsHeaders()}});
    return recBody({ok:false,error:"invalid_endpoint"},400);
  }catch(e){return recBody({ok:false,error:e.message==="busy"?"recommendations_busy":"temporarily_unavailable"},e.message==="busy"?429:503);}
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);

    if (request.method === "OPTIONS" && url.pathname === "/api/analytics/bot-view") {
      const origin = request.headers.get("Origin");
      return new Response(null, {
        status: origin === VIEW_ORIGIN ? 204 : 403, headers: viewCors(origin)
      });
    }
    if (request.method === "POST" && url.pathname === "/api/analytics/bot-view") {
      return handleBotView(request, env);
    }

    if (request.method === "OPTIONS") {
      return new Response(null, { status: 204, headers: corsHeaders() });
    }

    if (request.method === "GET" && url.pathname === "/health") {
      return json({
        ok: true,
        service: "spicychat-archive-import",
        accepts: "SpicyChat QoL Bot Status Center export v1",
        publicSubmissionEndpoint: "/api/submissions/bot-status",
        publicSubmissionStatusEndpoint: "/api/submissions/status",
        adminSubmissionEndpoint: "/api/admin/submissions",
        translationEndpoint: "/api/translate",
        archiveFieldPresenceEndpoint: "/api/archive-field-presence",
        communityTagLookupEndpoint: "/api/community-tags/lookup",
        communityTagManifestEndpoint: "/api/community-tags/manifest",
        publicBotTextEndpoint: "/api/archive/bot/{uuid}.txt",
        referenceMetadataEndpoint: "/api/archive/reference/{creationType}/{uuid}",
        recommendationsManifestEndpoint: REC_PREFIX+"/manifest",
        botViewEndpoint: "/api/analytics/bot-view",
      });
    }


    if (request.method === "GET" && url.pathname === "/api/submissions/status") {
      return json({ok:true, ...(await submissionQuotaStatus(env))});
    }

    if (request.method === "GET" && url.pathname === "/api/community-tags/manifest") {
      const manifest = await communityTagManifest(env);
      return manifest ? json({ ok: true, ...manifest }) :
        json({ ok: false, error: "community_index_unavailable" }, 503);
    }
    if (request.method === "POST" && url.pathname === "/api/community-tags/lookup") {
      return handleCommunityTagLookup(request, env);
    }

    if(url.pathname.startsWith(REC_PREFIX+"/"))return handleRecommendations(request,env,url);

    const reference = url.pathname.match(/^\/api\/archive\/reference\/([^/]+)\/([^/]+)$/);
    if (reference && request.method === "GET") return handleArchiveReference(request, env, reference[1], reference[2]);
    if (reference) return json({ok:false,error:"method_not_allowed"},405);

    // One validated ID per request. Never enumerate the R2 archive.
    const readableBot = url.pathname.match(/^\/api\/archive\/bot\/([^/]+)\.txt$/i);
    if (request.method === "GET" && readableBot) {
      return handleArchiveBotText(request, env, readableBot[1]);
    }

    if (request.method === "POST" && url.pathname === "/api/translate") {
      return handleTranslation(request);
    }

    if (request.method === "POST" && url.pathname === "/api/archive-field-presence") {
      return handleArchiveFieldPresence(request, env);
    }

    // -----------------------------------------------------------------------
    // EXISTING TRUSTED DIRECT-IMPORT ROUTE.
    // Keep this path and its behavior unchanged.
    // -----------------------------------------------------------------------
    if (request.method === "POST" && url.pathname === "/api/imports/bot-status") {
      if (!env.IMPORT_TOKEN) {
        return json({ ok: false, error: "import_token_not_configured" }, 503);
      }

      const auth = request.headers.get("Authorization") || "";
      const supplied = auth.startsWith("Bearer ") ? auth.slice(7).trim() : "";
      if (!(await sameToken(supplied, env.IMPORT_TOKEN))) {
        return json({ ok: false, error: "unauthorized" }, 401);
      }

      if (!(await submissionWritesAllowed(env))) return submissionPaused();
      const announced = Number(request.headers.get("Content-Length") || 0);
      if (announced > MAX_UPLOAD_BYTES) {
        return json({ ok: false, error: "upload_too_large", maxBytes: MAX_UPLOAD_BYTES }, 413);
      }

      const body = await request.arrayBuffer();
      if (!body.byteLength) {
        return json({ ok: false, error: "empty_upload" }, 400);
      }
      if (body.byteLength > MAX_UPLOAD_BYTES) {
        return json({ ok: false, error: "upload_too_large", maxBytes: MAX_UPLOAD_BYTES }, 413);
      }

      const bytes = new Uint8Array(body);
      const isGzip =
        request.headers.get("Content-Encoding")?.toLowerCase() === "gzip" ||
        (bytes.length >= 2 && bytes[0] === 0x1f && bytes[1] === 0x8b);

      const now = new Date();
      let safeBody;
      try {
        const raw=isGzip?await decompressGzip(bytes):bytes;
        if(raw.byteLength>MAX_PUBLIC_DECOMPRESSED_BYTES)return json({ok:false,error:"upload_too_large"},413);
        const sanitized=sanitizePublicPayload(JSON.parse(new TextDecoder().decode(raw)),now.toISOString());
        if(!sanitized.payload.savedCopies.length)return json({ok:false,error:"no_usable_bot_snapshots"},400);
        safeBody=await gzipBytes(new TextEncoder().encode(JSON.stringify(sanitized.payload)));
      } catch {return json({ok:false,error:"invalid_export"},400);}
      const stamp=now.toISOString().replace(/[:.]/g,"-"),id=crypto.randomUUID();
      const key=`${QUEUE_PREFIX}/${stamp}-${id}.json.gz`;
      await env.ARCHIVE_BUCKET.put(key,safeBody,{
        httpMetadata:{contentType:"application/gzip",cacheControl:"no-store"},
        customMetadata:{filename:"public-bot-hints.json",uploadedAt:now.toISOString(),source:"spicychat-qol-bot-status-center"}
      });
      return json({
        ok: true,
        queued: true,
        queueId: id,
        bytes: safeBody.byteLength,
        compressed: true,
      }, 202);
    }

    // -----------------------------------------------------------------------
    // PUBLIC, ANONYMOUS, UNTRUSTED SUBMISSION ROUTE.
    // No admin token is accepted or required here.
    // -----------------------------------------------------------------------
    if (request.method === "POST" && url.pathname === "/api/submissions/bot-status") {
      return handlePublicSubmission(request, env);
    }

    // -----------------------------------------------------------------------
    // ADMIN REVIEW API. Uses the SAME IMPORT_TOKEN as trusted direct import.
    // -----------------------------------------------------------------------
    if (request.method === "GET" && url.pathname === "/api/admin/submissions") {
      return handleAdminList(request, env, url);
    }

    const detailMatch = url.pathname.match(/^\/api\/admin\/submissions\/([a-f0-9-]+)$/i);
    if (request.method === "GET" && detailMatch) {
      return handleAdminDetail(request, env, detailMatch[1], url);
    }

    const actionMatch = url.pathname.match(/^\/api\/admin\/submissions\/([a-f0-9-]+)\/action$/i);
    if (request.method === "POST" && actionMatch) {
      return handleAdminAction(request, env, actionMatch[1]);
    }

    return json({ ok: false, error: "not_found" }, 404);
  },

  async scheduled(_event, env, ctx) {
    ctx.waitUntil(cleanupRejectedPayloads(env));
  },
};


