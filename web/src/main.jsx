import React, { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import languages from "../../songcraft/languages.json";
import "./studio.css";

function durationLabel(seconds) {
  return seconds % 60
    ? seconds < 60
      ? seconds + " sec"
      : Math.floor(seconds / 60) + " min 30 sec"
    : seconds / 60 + " min";
}

const starting = {
  prompt: "",
  seconds: 30,
  language: "en",
  instrumental: false,
  lyrics: "",
  caption: "",
};
const examples = {
  "Midnight pop":
    "A dreamy synth-pop song about catching the last train home. Intimate verses, a bright chorus, and warm analog bass.",
  "Coffeehouse folk":
    "A gentle acoustic folk song about two strangers meeting in a coffee shop on a rainy morning.",
  "Neon house":
    "A driving house track about the city waking up at midnight, with pulsing bass and sparkling arpeggios.",
};
const songTypes = [
  "Pop",
  "Rock",
  "Hip-hop / Rap",
  "R&B / Soul",
  "Acoustic folk",
  "Country",
  "Jazz",
  "Classical",
  "Electronic dance",
  "Lo-fi",
  "Indian film",
  "Devotional",
  "Romantic ballad",
  "Party anthem",
  "Lullaby",
];

function readSongType(prompt) {
  const [firstLine, ...lines] = prompt.split("\n");
  const type = songTypes.find((name) => firstLine === "Song type: " + name);
  return type ? { type, prompt: lines.join("\n") } : { type: "", prompt };
}

const labels = {
  ready: "Ready to play",
  draft: "Lyrics ready",
  queued: "Queued",
  planning: "Writing lyrics",
  rendering: "Rendering audio",
  verifying: "Checking audio",
  failed: "Failed",
};
async function request(path, options) {
  const response = await fetch(path, options);
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new Error(
      typeof body.detail === "string"
        ? body.detail
        : "The studio could not complete this request.",
    );
  }
  return response.json();
}

function Cassette() {
  return (
    <div className="cassette" aria-hidden="true">
      <div className="screw tl" />
      <div className="screw tr" />
      <div className="screw bl" />
      <div className="screw br" />
      <div className="tape-label">
        <span>SONGCRAFT</span>
        <b>A</b>
        <div className="stripe" />
      </div>
      <div className="spools">
        <i />
        <em />
        <i />
      </div>
      <div className="lip">
        <i />
        <i />
      </div>
    </div>
  );
}

function Studio() {
  const [songType, setSongType] = useState("");
  const [form, setForm] = useState(starting),
    [songs, setSongs] = useState([]),
    [offset, setOffset] = useState(0);
  const [online, setOnline] = useState(null),
    [busy, setBusy] = useState(false),
    [error, setError] = useState("");
  const [selected, setSelected] = useState(null),
    [detail, setDetail] = useState(null);
  function change(field, value) {
    setForm((old) => ({
      ...old,
      [field]: value,
      ...(field === "prompt" ? { caption: "" } : {}),
    }));
  }
  const brief = songType
    ? ["Song type: " + songType, form.prompt.trim()].filter(Boolean).join("\n")
    : form.prompt.trim();
  const canCompose = !busy && brief.length >= 3 && brief.length <= 2000;
  useEffect(() => {
    let active = true;
    async function poll() {
      try {
        const rows = await request("/api/songs?offset=" + offset);
        if (active) setSongs(rows);
        if (selected) {
          const current =
            rows.find((s) => s.id === selected) ||
            (await request("/api/songs/" + selected));
          if (active) setDetail(current);
        } else if (active && rows.length) setSelected(rows[0].id);
      } catch (e) {
        if (active) setError(e.message);
      }
    }
    poll();
    const timer = setInterval(poll, 1800);
    return () => {
      active = false;
      clearInterval(timer);
    };
  }, [offset, selected]);
  useEffect(() => {
    let active = true;
    const ping = () =>
      request("/api/engine")
        .then((r) => {
          if (active) setOnline(r.online);
        })
        .catch(() => {
          if (active) setOnline(false);
        });
    ping();
    const timer = setInterval(ping, 12000);
    return () => {
      active = false;
      clearInterval(timer);
    };
  }, []);
  async function submit(spec, preview = false) {
    setBusy(true);
    setError("");
    try {
      const payload = Object.fromEntries(
        Object.keys(starting).map((k) => [k, spec[k]]),
      );
      const row = await request("/api/songs", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ...payload, preview }),
      });
      setOffset(0);
      setDetail(row);
      setSelected(row.id);
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }
  function editLyrics() {
    const saved = readSongType(detail.prompt);
    setSongType(saved.type);
    setForm({
      ...Object.fromEntries(
        Object.keys(starting).map((k) => [k, detail[k] ?? starting[k]]),
      ),
      prompt: saved.prompt,
    });
    requestAnimationFrame(() => document.querySelector("#lyrics")?.focus());
  }
  return (
    <>
      <header>
        <div className="shell nav">
          <div className="brand">
            <span className="logo">♪</span>Songcraft
          </div>
          <div className="connection">
            <i className={online ? "on" : ""} />
            {online === null
              ? "Checking engine"
              : online
                ? "Engine online"
                : "Engine offline"}
          </div>
        </div>
      </header>
      <main className="shell">
        <section className="hero">
          <div>
            <div className="eyebrow">SONGCRAFT / WORKSTATION</div>
            <h1>
              Recording studio<span>.</span>
            </h1>
            <p>Start with a scene, a sound, or a line you can’t shake.</p>
          </div>
          <Cassette />
        </section>
        <div className="desk">
          <section className="panel compose">
            <div className="section-title">
              <span className="light" /> <h2>Compose</h2>
            </div>
            <label htmlFor="song-type">Song type</label>
            <select
              className="song-type"
              id="song-type"
              value={songType}
              onChange={(e) => {
                setSongType(e.target.value);
                change("caption", "");
              }}
            >
              <option value="">Choose from my prompt</option>
              {songTypes.map((type) => (
                <option key={type}>{type}</option>
              ))}
            </select>
            <label htmlFor="prompt">
              {songType ? "Song idea (optional)" : "Song prompt"}
            </label>
            <textarea
              id="prompt"
              rows="4"
              maxLength="2000"
              value={form.prompt}
              onChange={(e) => change("prompt", e.target.value)}
              placeholder="A dusty soul groove about finding an old photograph, with brushed drums and a soaring chorus…"
            />
            {brief.length > 2000 && (
              <p role="alert">
                Shorten your idea by {brief.length - 2000} characters to include
                this song type.
              </p>
            )}
            <div className="examples">
              {Object.keys(examples).map((key) => (
                <button
                  key={key}
                  onClick={() => change("prompt", examples[key])}
                >
                  {key}
                </button>
              ))}
            </div>
            <div className="settings">
              <div>
                <label htmlFor="duration">Duration</label>
                <select
                  id="duration"
                  value={form.seconds}
                  onChange={(e) => change("seconds", +e.target.value)}
                >
                  {[30, 60, 90, 120, 180, 210, 240].map((x) => (
                    <option key={x} value={x}>
                      {durationLabel(x)}
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label htmlFor="language">Song language</label>
                <select
                  id="language"
                  disabled={form.instrumental}
                  value={form.language}
                  onChange={(e) => change("language", e.target.value)}
                >
                  {Object.entries(languages).map(([k, v]) => (
                    <option key={k} value={k}>
                      {v}
                    </option>
                  ))}
                </select>
              </div>
            </div>
            <label className="toggle">
              <input
                type="checkbox"
                checked={form.instrumental}
                onChange={(e) => change("instrumental", e.target.checked)}
              />
              Instrumental only
            </label>
            {form.language === "te" && !form.instrumental && (
              <p className="language-note">Telugu vocals use a synthesized melodic voice. Preview the lyrics to check the wording before generating.</p>
            )}
            {!form.instrumental && (
              <details
                className="custom-lyrics"
                open={form.caption ? true : undefined}
              >
                <summary>Use your own lyrics</summary>
                <label htmlFor="lyrics">Lyrics for this take</label>
                <textarea
                  id="lyrics"
                  rows="7"
                  maxLength="8000"
                  value={form.lyrics}
                  onChange={(e) => change("lyrics", e.target.value)}
                />
              </details>
            )}
            <div className="actions">
              <button
                className="primary"
                disabled={!canCompose}
                onClick={() => submit({ ...form, prompt: brief })}
              >
                ♫ &nbsp; Generate song
              </button>
              {!form.instrumental && (
                <button
                  disabled={!canCompose}
                  onClick={() => submit({ ...form, prompt: brief }, true)}
                >
                  Preview lyrics
                </button>
              )}
            </div>
            {error && <p role="alert">{error}</p>}
          </section>
          <section className="panel monitor">
            <div className="section-title">
              <span className="light amber" />
              <h2>Playback</h2>
            </div>
            {detail ? (
              <div className="take" key={detail.id}>
                <div className="eyebrow">
                  TAKE {detail.id.slice(0, 6).toUpperCase()} ·{" "}
                  {durationLabel(detail.seconds)} �{" "}
                  {detail.instrumental
                    ? "Instrumental"
                    : languages[detail.language]}
                </div>
                <h3>{detail.prompt}</h3>
                <p role="status">{labels[detail.state]}</p>
                {detail.state === "failed" && (
                  <p className="error">{detail.error}</p>
                )}
                {detail.state === "ready" && (
                  <>
                    <audio
                      controls
                      preload="metadata"
                      src={"/api/songs/" + detail.id + "/audio"}
                    />
                    <a
                      className="download"
                      href={"/api/songs/" + detail.id + "/audio?download=true"}
                    >
                      Download WAV
                    </a>
                  </>
                )}
                {detail.lyrics && !detail.instrumental && (
                  <details open={detail.state === "draft"}>
                    <summary>Lyrics</summary>
                    <pre>{detail.lyrics}</pre>
                  </details>
                )}
                <div className="actions">
                  {detail.state === "draft" && (
                    <button onClick={editLyrics}>
                      Edit lyrics in composer
                    </button>
                  )}
                  {["draft", "ready", "failed"].includes(detail.state) && (
                    <button disabled={busy} onClick={() => submit(detail)}>
                      {detail.state === "draft"
                        ? "Render this draft"
                        : detail.state === "ready"
                          ? "Generate variation"
                          : "Retry take"}
                    </button>
                  )}
                </div>
              </div>
            ) : (
              <div className="empty">
                <div className="meters" aria-hidden="true">
                  {[10, 24, 17, 38, 52, 30, 65, 40, 55, 33, 22, 35, 17, 10].map(
                    (h, i) => (
                      <i key={i} style={{ height: h }} />
                    ),
                  )}
                </div>
                <h3>No take selected</h3>
                <p>Generate a song to hear it here.</p>
              </div>
            )}
          </section>
        </div>
        <section className="library">
          <div className="section-title">
            <h2>Take library</h2>
          </div>
          {songs.length ? (
            <div className="rows">
              {songs.map((s) => (
                <button
                  aria-pressed={s.id === selected}
                  key={s.id}
                  onClick={() => {
                    setSelected(s.id);
                    setDetail(s);
                  }}
                >
                  <b>♪</b>
                  <span>{s.prompt}</span>
                  <small>
                    {labels[s.state]} · {durationLabel(s.seconds)} �{" "}
                    {s.instrumental ? "Instrumental" : languages[s.language]}
                  </small>
                </button>
              ))}
            </div>
          ) : (
            <p>
              {offset ? "No more takes." : "Your saved takes will appear here."}
            </p>
          )}
          <div className="actions">
            {offset > 0 && (
              <button onClick={() => setOffset((x) => Math.max(0, x - 25))}>
                Newer takes
              </button>
            )}
            {songs.length === 25 && (
              <button onClick={() => setOffset((x) => x + 25)}>
                Older takes
              </button>
            )}
          </div>
        </section>
      </main>
    </>
  );
}
createRoot(document.getElementById("root")).render(<Studio />);
