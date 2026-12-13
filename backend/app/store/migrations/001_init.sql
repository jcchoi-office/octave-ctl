CREATE TABLE tracks (
  id            TEXT PRIMARY KEY,
  original_name TEXT NOT NULL,
  size_bytes    INTEGER NOT NULL,
  duration_sec  REAL NOT NULL,
  quality       TEXT NOT NULL CHECK (quality IN ('standard', 'best')),
  status        TEXT NOT NULL CHECK (status IN ('queued', 'separating', 'ready', 'failed', 'canceled')),
  progress      REAL NOT NULL DEFAULT 0,
  error         TEXT,
  created_at    TEXT NOT NULL,
  updated_at    TEXT NOT NULL
);

CREATE INDEX tracks_status_created ON tracks (status, created_at);

CREATE TABLE renders (
  track_id   TEXT NOT NULL REFERENCES tracks(id) ON DELETE CASCADE,
  semitones  INTEGER NOT NULL CHECK (semitones BETWEEN -36 AND 36 AND semitones <> 0),
  status     TEXT NOT NULL CHECK (status IN ('queued', 'rendering', 'ready', 'failed')),
  error      TEXT,
  created_at TEXT NOT NULL,
  PRIMARY KEY (track_id, semitones)
);
