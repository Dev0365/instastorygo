(() => {
  "use strict";

  const $ = (selector, root = document) => root.querySelector(selector);
  const $$ = (selector, root = document) => Array.from(root.querySelectorAll(selector));

  /* ---------- Search ---------- */
  const form = $("#search-form");
  if (form) {
    const input = $("#search-input", form);
    const button = $("#search-btn", form);
    const hint = $("#search-hint");
    const resultsBox = $("#search-results");
    const defaultHint = hint ? hint.textContent : "";
    let busy = false;

    const clearResults = () => {
      if (!resultsBox) return;
      resultsBox.hidden = true;
      resultsBox.textContent = "";
    };

    const showResults = (results) => {
      if (!resultsBox) return;
      resultsBox.textContent = "";
      const label = document.createElement("p");
      label.className = "results-label";
      label.textContent = resultsBox.dataset.label || "";
      resultsBox.appendChild(label);
      results.forEach((item) => {
        const link = document.createElement("a");
        link.className = "chip";
        link.href = item.url;
        link.textContent = `@${item.username}`;
        resultsBox.appendChild(link);
      });
      resultsBox.hidden = false;
    };

    const setBusy = (state) => {
      busy = state;
      button.disabled = state;
      const spinner = $(".spinner", button);
      const label = $(".btn-label", button);
      if (spinner) spinner.hidden = !state;
      if (label) label.style.opacity = state ? "0.65" : "1";
    };

    const showError = (message) => {
      if (!hint) return;
      hint.textContent = message;
      hint.classList.add("is-error");
    };

    const resetHint = () => {
      if (!hint) return;
      hint.textContent = defaultHint;
      hint.classList.remove("is-error");
    };

    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      if (busy) return;
      const value = input.value.trim();
      if (!value) {
        input.focus();
        return;
      }

      setBusy(true);
      resetHint();
      clearResults();
      try {
        const response = await fetch(`/api/search?q=${encodeURIComponent(value)}`, {
          headers: { Accept: "application/json" },
        });
        let payload = null;
        try {
          payload = await response.json();
        } catch (_) {
          payload = null;
        }
        if (response.ok && payload && payload.ok) {
          const results = Array.isArray(payload.results) ? payload.results : [];
          if (results.length === 1) {
            window.location.assign(results[0].url);
            return;
          }
          if (results.length > 1) {
            showResults(results);
            return;
          }
          window.location.assign(payload.url);
          return;
        }
        if (payload && payload.message) {
          showError(payload.message);
          return;
        }
        const error = payload && payload.error;
        if (error === "rate_limited") showError(form.dataset.errRate);
        else if (error === "invalid") showError(form.dataset.errInvalid);
        else showError(form.dataset.errNotFound);
      } catch (_) {
        showError(form.dataset.errGeneric);
      } finally {
        setBusy(false);
      }
    });

    input.addEventListener("input", () => {
      if (hint && hint.classList.contains("is-error")) resetHint();
    });
  }

  /* ---------- Story viewer ---------- */
  const dataEl = $("#profile-data");
  const viewer = $("#viewer");
  if (!dataEl || !viewer) return;

  let profile = null;
  try {
    profile = JSON.parse(dataEl.textContent);
  } catch (_) {
    profile = null;
  }
  if (!profile) return;

  const groups = {
    stories: profile.stories || [],
    posts: profile.posts || [],
  };
  (profile.highlights || []).forEach((highlight, index) => {
    groups[`highlight-${index}`] = highlight.items || [];
  });

  const stage = $(".viewer-stage", viewer);
  const mediaBox = $("#viewer-media", viewer);
  const progress = $("#viewer-progress", viewer);
  const captionEl = $("#viewer-caption", viewer);
  const timeEl = $("#viewer-time", viewer);
  const downloadEl = $("#viewer-download", viewer);
  const permalinkEl = $("#viewer-permalink", viewer);
  const avatarEl = $("#viewer-avatar", viewer);
  const closeBtn = $("#viewer-close", viewer);
  const fallbackAvatar = "/static/img/avatar.svg";

  let groupKey = null;
  let index = 0;
  let timer = null;
  let currentVideo = null;
  let lastFocus = null;

  const items = () => groups[groupKey] || [];
  const current = () => items()[index] || null;

  const timeLabel = (ts) => {
    if (!ts) return "";
    const seconds = Math.max(0, Math.floor(Date.now() / 1000 - Number(ts)));
    if (seconds < 60) return "just now";
    if (seconds < 3600) return `${Math.floor(seconds / 60)}m ago`;
    if (seconds < 86400) return `${Math.floor(seconds / 3600)}h ago`;
    return `${Math.floor(seconds / 86400)}d ago`;
  };

  const buildProgress = (count) => {
    progress.innerHTML = "";
    for (let i = 0; i < count; i += 1) {
      const bar = document.createElement("div");
      bar.className = "bar";
      bar.appendChild(document.createElement("span"));
      progress.appendChild(bar);
    }
  };

  const paintProgress = (active, ratio) => {
    const fills = $$(".bar span", progress);
    fills.forEach((fill, i) => {
      if (i < active) {
        fill.style.transition = "none";
        fill.style.width = "100%";
      } else if (i > active) {
        fill.style.transition = "none";
        fill.style.width = "0%";
      } else {
        const value = Math.min(100, Math.max(0, (ratio || 0) * 100));
        fill.style.width = `${value}%`;
      }
    });
  };

  const clearTimer = () => {
    if (timer) {
      clearTimeout(timer);
      timer = null;
    }
  };

  const stopVideo = () => {
    if (currentVideo) {
      currentVideo.pause();
      currentVideo.removeAttribute("src");
      currentVideo.load();
      currentVideo = null;
    }
  };

  const render = () => {
    clearTimer();
    stopVideo();

    const item = current();
    if (!item) {
      close();
      return;
    }

    mediaBox.innerHTML = "";

    if (item.kind === "video") {
      const video = document.createElement("video");
      video.src = item.url;
      if (item.thumbnail) video.poster = item.thumbnail;
      video.playsInline = true;
      video.controls = true;
      video.autoplay = true;
      video.muted = true;
      video.addEventListener("ended", () => go(index + 1));
      video.addEventListener("timeupdate", () => {
        if (video.duration) paintProgress(index, video.currentTime / video.duration);
      });
      video.addEventListener("error", () => {
        paintProgress(index, 0);
        timer = setTimeout(() => go(index + 1), 2500);
      });
      mediaBox.appendChild(video);
      currentVideo = video;
      paintProgress(index, 0);
      const playback = video.play();
      if (playback && playback.catch) playback.catch(() => {});
    } else {
      const img = document.createElement("img");
      img.src = item.url;
      img.alt = item.caption || `Story ${index + 1}`;
      img.decoding = "async";
      mediaBox.appendChild(img);
      paintProgress(index, 0);

      const fill = $$(".bar span", progress)[index];
      if (fill) {
        fill.style.transition = "none";
        fill.style.width = "0%";
        void fill.offsetWidth;
        fill.style.transition = "width 5s linear";
        fill.style.width = "100%";
      }
      timer = setTimeout(() => go(index + 1), 5000);
    }

    captionEl.textContent = item.caption || "";
    timeEl.textContent = timeLabel(item.timestamp);
    avatarEl.src = profile.avatar || fallbackAvatar;

    const downloadUrl = item.url.startsWith("http")
      ? `/api/download?u=${encodeURIComponent(item.url)}&name=${encodeURIComponent(
          item.download_name || "instagram-media"
        )}`
      : item.url;
    downloadEl.href = downloadUrl;
    downloadEl.setAttribute("download", item.download_name || "instagram-media");
    permalinkEl.href =
      item.permalink || `https://www.instagram.com/${profile.username}/`;
  };

  const go = (nextIndex) => {
    const total = items().length;
    if (!total) return;
    if (nextIndex >= total) {
      close();
      return;
    }
    index = Math.max(0, nextIndex);
    render();
  };

  const open = (key, startIndex) => {
    groupKey = key;
    index = Math.max(0, Number(startIndex) || 0);
    buildProgress(items().length);
    lastFocus = document.activeElement;
    viewer.hidden = false;
    document.body.style.overflow = "hidden";
    render();
    closeBtn.focus({ preventScroll: true });
  };

  function close() {
    clearTimer();
    stopVideo();
    viewer.hidden = true;
    document.body.style.overflow = "";
    groupKey = null;
    if (lastFocus && typeof lastFocus.focus === "function") {
      lastFocus.focus({ preventScroll: true });
    }
  }

  $$("[data-group][data-index]").forEach((el) => {
    el.addEventListener("click", () => {
      open(el.dataset.group, Number(el.dataset.index));
    });
  });

  closeBtn.addEventListener("click", close);
  $(".viewer-backdrop", viewer).addEventListener("click", close);
  $("#viewer-prev", viewer).addEventListener("click", () => go(index - 1));
  $("#viewer-next", viewer).addEventListener("click", () => go(index + 1));

  document.addEventListener("keydown", (event) => {
    if (viewer.hidden) return;
    if (event.key === "Escape") {
      event.preventDefault();
      close();
    } else if (event.key === "ArrowRight") {
      event.preventDefault();
      go(index + 1);
    } else if (event.key === "ArrowLeft") {
      event.preventDefault();
      go(index - 1);
    }
  });

  let touchStartX = null;
  stage.addEventListener(
    "touchstart",
    (event) => {
      touchStartX = event.changedTouches[0].clientX;
    },
    { passive: true }
  );
  stage.addEventListener(
    "touchend",
    (event) => {
      if (touchStartX === null) return;
      const delta = event.changedTouches[0].clientX - touchStartX;
      touchStartX = null;
      if (Math.abs(delta) < 45) return;
      if (delta < 0) go(index + 1);
      else go(index - 1);
    },
    { passive: true }
  );

  /* ---------- Recent lookups (browser only) ---------- */
  const RECENT_KEY = "isg.recent";
  const RECENT_MAX = 8;
  const VALID = /^[a-z0-9._]{1,30}$/i;

  const readRecent = () => {
    try {
      const raw = JSON.parse(window.localStorage.getItem(RECENT_KEY) || "[]");
      return Array.isArray(raw) ? raw.filter((v) => typeof v === "string" && VALID.test(v)) : [];
    } catch (_) {
      return [];
    }
  };

  const writeRecent = (list) => {
    try {
      window.localStorage.setItem(RECENT_KEY, JSON.stringify(list.slice(0, RECENT_MAX)));
    } catch (_) {
      /* storage disabled */
    }
  };

  const profileMeta = $('meta[name="isg-profile"]');
  if (profileMeta) {
    const name = (profileMeta.getAttribute("content") || "").toLowerCase();
    if (VALID.test(name)) {
      writeRecent([name, ...readRecent().filter((item) => item !== name)]);
    }
  }

  const recentBox = $("#recent-lookups");
  if (recentBox) {
    const listEl = $("#recent-list");
    const render = () => {
      const items = readRecent();
      listEl.textContent = "";
      items.forEach((name) => {
        const link = document.createElement("a");
        link.className = "chip";
        link.href = `/${encodeURIComponent(name)}/`;
        link.textContent = `@${name}`;
        listEl.appendChild(link);
      });
      recentBox.hidden = items.length === 0;
    };
    const clearBtn = $("#recent-clear");
    if (clearBtn) {
      clearBtn.addEventListener("click", () => {
        try {
          window.localStorage.removeItem(RECENT_KEY);
        } catch (_) {
          /* storage disabled */
        }
        render();
      });
    }
    render();
  }
})();
