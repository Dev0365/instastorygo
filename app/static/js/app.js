(() => {
  "use strict";

  const $ = (selector, root = document) => root.querySelector(selector);
  const $$ = (selector, root = document) => Array.from(root.querySelectorAll(selector));
  const safeUrl = (value) => {
    try {
      const url = new URL(value);
      return url.protocol === "https:" &&
        (url.hostname === "cdninstagram.com" ||
          url.hostname.endsWith(".cdninstagram.com") ||
          url.hostname === "fbcdn.net" ||
          url.hostname.endsWith(".fbcdn.net"));
    } catch (_) {
      return false;
    }
  };
  const proxyUrl = (url, filename) =>
    `/api/download?u=${encodeURIComponent(url)}&name=${encodeURIComponent(filename || "instagram-media")}`;

  /* Profile search */
  const form = $("#search-form");
  if (form) {
    const input = $("#search-input", form);
    const button = $("#search-btn", form);
    const hint = $("#search-hint");
    const resultsBox = $("#search-results");
    const defaultHint = hint ? hint.textContent : "";
    let busy = false;

    const renderSearchResults = (results) => {
      if (!resultsBox) return;
      resultsBox.textContent = "";
      const label = document.createElement("p");
      label.className = "results-label";
      label.textContent = resultsBox.dataset.label || "Matching profiles";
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

    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      if (busy) return;
      const value = input.value.trim();
      if (!value) {
        input.focus();
        return;
      }
      busy = true;
      button.disabled = true;
      $(".spinner", button).hidden = false;
      try {
        const response = await fetch(`/api/search?q=${encodeURIComponent(value)}`, {
          headers: { Accept: "application/json" },
        });
        const payload = await response.json().catch(() => null);
        if (response.ok && payload && payload.ok) {
          const results = Array.isArray(payload.results) ? payload.results : [];
          if (results.length > 1) {
            renderSearchResults(results);
          } else if (results.length === 1) {
            window.location.assign(results[0].url);
          } else if (hint) {
            hint.textContent = "No profile was returned by the connected API.";
          }
          return;
        }
        if (hint) {
          hint.textContent = payload && payload.message
            ? payload.message
            : "Unable to retrieve a profile. Check the username and try again.";
          hint.classList.add("is-error");
        }
      } catch (_) {
        if (hint) {
          hint.textContent = "The profile lookup could not be completed. Please try again.";
          hint.classList.add("is-error");
        }
      } finally {
        busy = false;
        button.disabled = false;
        $(".spinner", button).hidden = true;
      }
    });

    input.addEventListener("input", () => {
      if (hint && hint.classList.contains("is-error")) {
        hint.textContent = defaultHint;
        hint.classList.remove("is-error");
      }
    });
    $("#search-clear")?.addEventListener("click", () => {
      input.value = "";
      if (hint) {
        hint.textContent = defaultHint;
        hint.classList.remove("is-error");
      }
      if (resultsBox) {
        resultsBox.hidden = true;
        resultsBox.textContent = "";
      }
      input.focus();
    });
  }

  /* Shared profile media panel */
  const dataEl = $("#profile-data");
  const storyViewer = $("#viewer");
  const postViewer = $("#post-viewer");
  if (dataEl && storyViewer && postViewer) {
    let profile = null;
    try {
      profile = JSON.parse(dataEl.textContent);
    } catch (_) {
      profile = null;
    }

    if (profile) {
      const mediaGrid = $("#media-grid");
      const mediaEmpty = $("#media-empty");
      const mediaPanel = $("#media-panel");
      const tabs = $$("[data-gallery-tab]");
      const postMedia = $("#post-media");
      const postCaption = $("#post-caption");
      const postStats = $("#post-stats");
      const postDots = $("#post-dots");
      const postCounter = $("#post-counter");
      const postPrev = $("#post-prev");
      const postNext = $("#post-next");
      const postDownload = $("#post-download");
      let activeTab = "posts";
      let selectedPost = null;
      let slideIndex = 0;
      let postFocus = null;
      let lastFocus = null;
      let storyGroup = null;
      let storyIndex = 0;
      let storyTimer = null;
      let storyVideo = null;

      const groups = { stories: profile.stories || [] };
      (profile.highlights || []).forEach((highlight, index) => {
        groups[`highlight-${index}`] = highlight.items || [];
      });

      const mediaForPost = (post) =>
        post.kind === "carousel" && Array.isArray(post.children) && post.children.length
          ? post.children
          : [post];

      const formatDate = (timestamp) => {
        if (!timestamp) return "";
        const date = new Date(Number(timestamp) * 1000);
        return Number.isNaN(date.getTime())
          ? ""
          : date.toLocaleDateString(undefined, { year: "numeric", month: "short", day: "numeric" });
      };

      const makeDownload = (url, name, parent) => {
        if (!safeUrl(url)) return;
        const link = document.createElement("a");
        link.className = "media-download";
        link.href = proxyUrl(url, name);
        link.download = name || "instagram-media";
        link.textContent = "Download";
        parent.appendChild(link);
      };

      const storyMessage = (tab) => {
        if (tab === "stories" && profile.stories_supported) return "No Stories were returned for this profile.";
        if (tab === "stories") return mediaPanel.dataset.emptyStories;
        return mediaPanel.dataset.emptyHighlights;
      };

      const renderMedia = (tab) => {
        activeTab = tab;
        tabs.forEach((button) => {
          const selected = button.dataset.galleryTab === tab;
          button.setAttribute("aria-selected", String(selected));
          button.tabIndex = selected ? 0 : -1;
        });
        mediaPanel.setAttribute("aria-labelledby", `tab-${tab}`);
        mediaGrid.textContent = "";
        mediaEmpty.hidden = true;

        if (tab === "posts" || tab === "reels") {
          const posts = (profile.posts || []).filter((post) =>
            tab === "posts" || String(post.product_type || "").toUpperCase() === "REELS"
          );
          if (!posts.length) {
            mediaEmpty.textContent = mediaPanel.dataset[tab === "posts" ? "emptyPosts" : "emptyReels"];
            mediaEmpty.hidden = false;
            return;
          }
          posts.forEach((post, index) => {
            const button = document.createElement("button");
            button.type = "button";
            button.className = "media-card";
            button.dataset.postIndex = String(index);
            button.setAttribute("aria-label", `Open ${tab === "reels" ? "Reel" : "post"} ${index + 1}`);
            const image = document.createElement("img");
            image.src = post.thumbnail || post.url;
            image.alt = post.caption || "";
            image.loading = "lazy";
            image.decoding = "async";
            image.referrerPolicy = "no-referrer";
            button.appendChild(image);
            if (post.kind === "video") {
              const badge = document.createElement("span");
              badge.className = "play-badge";
              badge.textContent = "▶";
              button.appendChild(badge);
            }
            if (post.kind === "carousel" && post.children && post.children.length > 1) {
              const badge = document.createElement("span");
              badge.className = "carousel-badge";
              badge.setAttribute("aria-label", `${post.children.length} images`);
              badge.textContent = "▧";
              button.appendChild(badge);
            }
            mediaGrid.appendChild(button);
          });
          return;
        }

        if (tab === "stories") {
          const stories = profile.stories || [];
          stories.forEach((item, index) => mediaGrid.appendChild(storyCard(item, "stories", index)));
          if (!stories.length) {
            mediaEmpty.textContent = storyMessage(tab);
            mediaEmpty.hidden = false;
          }
          return;
        }

        if (tab === "highlights") {
          (profile.highlights || []).forEach((highlight, index) => {
            const button = document.createElement("button");
            button.type = "button";
            button.className = "media-card highlight-media-card";
            button.dataset.storyGroup = `highlight-${index}`;
            button.dataset.storyIndex = "0";
            button.setAttribute("aria-label", `Open highlight ${highlight.title || index + 1}`);
            const image = document.createElement("img");
            image.src = highlight.cover;
            image.alt = highlight.title || "";
            image.loading = "lazy";
            button.appendChild(image);
            const title = document.createElement("span");
            title.className = "highlight-title";
            title.textContent = highlight.title || "Highlight";
            button.appendChild(title);
            mediaGrid.appendChild(button);
          });
          if (!(profile.highlights || []).length) {
            mediaEmpty.textContent = mediaPanel.dataset.emptyHighlights;
            mediaEmpty.hidden = false;
          }
          return;
        }

        mediaEmpty.textContent = mediaPanel.dataset.emptyReposts;
        mediaEmpty.hidden = false;
      };

      function storyCard(item, group, index) {
        const button = document.createElement("button");
        button.type = "button";
        button.className = "media-card story-media-card";
        button.dataset.storyGroup = group;
        button.dataset.storyIndex = String(index);
        button.setAttribute("aria-label", `Open story ${index + 1}`);
        const image = document.createElement("img");
        image.src = item.thumbnail || item.url;
        image.alt = item.caption || "";
        image.loading = "lazy";
        button.appendChild(image);
        if (item.kind === "video") {
          const badge = document.createElement("span");
          badge.className = "play-badge";
          badge.textContent = "▶";
          button.appendChild(badge);
        }
        return button;
      }

      const openPost = (post, trigger) => {
        selectedPost = post;
        slideIndex = 0;
        postFocus = trigger;
        postViewer.hidden = false;
        document.body.style.overflow = "hidden";
        renderPostSlide();
        $("#post-viewer-close").focus({ preventScroll: true });
      };

      const renderPostSlide = () => {
        if (!selectedPost) return;
        const slides = mediaForPost(selectedPost);
        const slide = slides[slideIndex];
        postMedia.textContent = "";
        postDownload.hidden = true;
        if (slide.kind === "video") {
          const video = document.createElement("video");
          if (slide.thumbnail) video.poster = slide.thumbnail;
          video.controls = true;
          video.playsInline = true;
          video.autoplay = true;
          video.addEventListener("loadedmetadata", () => revealPostDownload(slide), { once: true });
          postMedia.appendChild(video);
          video.src = slide.url;
        } else {
          const image = document.createElement("img");
          image.alt = selectedPost.caption || `Post image ${slideIndex + 1}`;
          image.decoding = "async";
          image.addEventListener("load", () => revealPostDownload(slide), { once: true });
          postMedia.appendChild(image);
          image.src = slide.url;
        }
        postCaption.textContent = selectedPost.caption || "";
        postStats.textContent = "";
        if (selectedPost.likes !== null && selectedPost.likes !== undefined) {
          const likes = document.createElement("span");
          likes.textContent = `${Number(selectedPost.likes).toLocaleString()} likes`;
          postStats.appendChild(likes);
        }
        if (selectedPost.comments !== null && selectedPost.comments !== undefined) {
          const comments = document.createElement("span");
          comments.textContent = `${Number(selectedPost.comments).toLocaleString()} comments`;
          postStats.appendChild(comments);
        }
        const date = formatDate(selectedPost.timestamp);
        if (date) {
          const time = document.createElement("time");
          time.dateTime = new Date(Number(selectedPost.timestamp) * 1000).toISOString();
          time.textContent = date;
          postStats.appendChild(time);
        }
        postCounter.textContent = slides.length > 1 ? `${slideIndex + 1}/${slides.length}` : "";
        postPrev.hidden = slides.length < 2;
        postNext.hidden = slides.length < 2;
        postDots.textContent = "";
        slides.forEach((_, index) => {
          const dot = document.createElement("button");
          dot.type = "button";
          dot.className = index === slideIndex ? "post-dot is-active" : "post-dot";
          dot.setAttribute("aria-label", `Show image ${index + 1} of ${slides.length}`);
          dot.setAttribute("aria-current", index === slideIndex ? "true" : "false");
          dot.addEventListener("click", () => {
            slideIndex = index;
            renderPostSlide();
          });
          postDots.appendChild(dot);
        });
        const permalink = $("#post-permalink");
        permalink.href = selectedPost.permalink || profile.profile_url;
      };

      const revealPostDownload = (slide) => {
        if (!safeUrl(slide.url)) return;
        postDownload.href = proxyUrl(slide.url, slide.download_name);
        postDownload.download = slide.download_name || "instagram-media";
        postDownload.hidden = false;
      };

      const closePost = () => {
        postViewer.hidden = true;
        postMedia.textContent = "";
        document.body.style.overflow = "";
        selectedPost = null;
        if (postFocus && postFocus.focus) postFocus.focus({ preventScroll: true });
      };

      const moveSlide = (direction) => {
        if (!selectedPost) return;
        const count = mediaForPost(selectedPost).length;
        slideIndex = (slideIndex + direction + count) % count;
        renderPostSlide();
      };

      const renderStory = () => {
        clearTimeout(storyTimer);
        if (storyVideo) {
          storyVideo.pause();
          storyVideo.removeAttribute("src");
          storyVideo.load();
          storyVideo = null;
        }
        const item = (groups[storyGroup] || [])[storyIndex];
        const box = $("#viewer-media");
        box.textContent = "";
        if (!item) {
          closeStory();
          return;
        }
        const media = item.kind === "carousel" && item.children && item.children.length
          ? item.children[0]
          : item;
        const download = $("#viewer-download");
        download.hidden = true;
        const revealStoryDownload = () => {
          if (!safeUrl(media.url)) return;
          download.href = proxyUrl(media.url, media.download_name);
          download.download = media.download_name || "instagram-media";
          download.hidden = false;
        };
        if (media.kind === "video") {
          const video = document.createElement("video");
          video.controls = true;
          video.playsInline = true;
          video.autoplay = true;
          video.addEventListener("loadedmetadata", revealStoryDownload, { once: true });
          box.appendChild(video);
          video.src = media.url;
          storyVideo = video;
        } else {
          const image = document.createElement("img");
          image.alt = item.caption || "";
          image.addEventListener("load", revealStoryDownload, { once: true });
          box.appendChild(image);
          image.src = media.url;
          storyTimer = setTimeout(() => moveStory(1), 5000);
        }
        $("#viewer-caption").textContent = item.caption || "";
        $("#viewer-time").textContent = formatDate(item.timestamp);
        $("#viewer-avatar").src = profile.avatar || "/static/img/avatar.svg";
        $("#viewer-permalink").href = item.permalink || profile.profile_url;
        const progress = $("#viewer-progress");
        progress.textContent = "";
        (groups[storyGroup] || []).forEach((_, index) => {
          const bar = document.createElement("span");
          bar.className = index === storyIndex ? "story-progress-active" : "story-progress-bar";
          progress.appendChild(bar);
        });
      };

      const openStory = (group, index, trigger) => {
        storyGroup = group;
        storyIndex = index;
        lastFocus = trigger;
        storyViewer.hidden = false;
        document.body.style.overflow = "hidden";
        renderStory();
        $("#viewer-close").focus({ preventScroll: true });
      };

      function closeStory() {
        clearTimeout(storyTimer);
        if (storyVideo) {
          storyVideo.pause();
          storyVideo.removeAttribute("src");
          storyVideo.load();
          storyVideo = null;
        }
        storyViewer.hidden = true;
        document.body.style.overflow = "";
        storyGroup = null;
        if (lastFocus && lastFocus.focus) lastFocus.focus({ preventScroll: true });
      }

      function moveStory(direction) {
        const items = groups[storyGroup] || [];
        if (!items.length) return;
        const next = storyIndex + direction;
        if (next < 0 || next >= items.length) {
          closeStory();
          return;
        }
        storyIndex = next;
        renderStory();
      }

      tabs.forEach((button) => button.addEventListener("click", () => renderMedia(button.dataset.galleryTab)));
      $$(".tool-tabs [data-global-tab]").forEach((link) => {
        link.addEventListener("click", (event) => {
          const requested = link.dataset.globalTab === "post" ? "posts" : link.dataset.globalTab;
          if (!tabs.some((tab) => tab.dataset.galleryTab === requested)) return;
          event.preventDefault();
          renderMedia(requested);
          mediaPanel.scrollIntoView({ behavior: "smooth", block: "start" });
        });
      });
      document.addEventListener("click", (event) => {
        const postButton = event.target.closest("[data-post-index]");
        if (postButton) {
          const posts = (profile.posts || []).filter((post) =>
            activeTab !== "reels" || String(post.product_type || "").toUpperCase() === "REELS"
          );
          const post = posts[Number(postButton.dataset.postIndex)];
          if (post) openPost(post, postButton);
          return;
        }
        const storyButton = event.target.closest("[data-story-group]");
        if (storyButton) {
          openStory(storyButton.dataset.storyGroup, Number(storyButton.dataset.storyIndex), storyButton);
        }
      });
      $("#post-viewer-close").addEventListener("click", closePost);
      $$(".post-viewer-backdrop", postViewer).forEach((backdrop) => backdrop.addEventListener("click", closePost));
      postPrev.addEventListener("click", () => moveSlide(-1));
      postNext.addEventListener("click", () => moveSlide(1));
      $("#viewer-close").addEventListener("click", closeStory);
      $(".viewer-backdrop", storyViewer).addEventListener("click", closeStory);
      $("#viewer-prev").addEventListener("click", () => moveStory(-1));
      $("#viewer-next").addEventListener("click", () => moveStory(1));
      document.addEventListener("keydown", (event) => {
        if (!postViewer.hidden) {
          if (event.key === "Escape") closePost();
          else if (event.key === "ArrowRight") moveSlide(1);
          else if (event.key === "ArrowLeft") moveSlide(-1);
        } else if (!storyViewer.hidden) {
          if (event.key === "Escape") closeStory();
          else if (event.key === "ArrowRight") moveStory(1);
          else if (event.key === "ArrowLeft") moveStory(-1);
        }
      });

      let touchStartX = null;
      $(".post-viewer-image", postViewer).addEventListener("touchstart", (event) => {
        touchStartX = event.changedTouches[0].clientX;
      }, { passive: true });
      $(".post-viewer-image", postViewer).addEventListener("touchend", (event) => {
        if (touchStartX === null) return;
        const delta = event.changedTouches[0].clientX - touchStartX;
        touchStartX = null;
        if (Math.abs(delta) > 45) moveSlide(delta < 0 ? 1 : -1);
      }, { passive: true });

      $("#delete-profile")?.addEventListener("click", () => {
        const key = "isg.recent";
        try {
          const recent = JSON.parse(localStorage.getItem(key) || "[]");
          const current = (profile.username || "").toLowerCase();
          localStorage.setItem(key, JSON.stringify(recent.filter((name) => String(name).toLowerCase() !== current)));
        } catch (_) {
          /* Browser storage can be disabled. */
        }
        window.location.assign("/");
      });
      let initialTab = "posts";
      try {
        const requested = sessionStorage.getItem("isg.initialTab");
        if (requested && tabs.some((tab) => tab.dataset.galleryTab === requested)) {
          initialTab = requested;
        }
        sessionStorage.removeItem("isg.initialTab");
      } catch (_) {
        /* Session storage can be disabled. */
      }
      renderMedia(initialTab);
    }
  }

  /* Tool selection on the landing page is carried into the profile gallery. */
  if (!dataEl) {
    const toolCopy = {
    post: ["Instagram Post Viewer", "Look up a profile to browse posts returned by the connected API."],
    reels: ["Instagram Reels Viewer", "Look up a profile to browse media explicitly classified as Reels by the connected API."],
    stories: ["Instagram Story Viewer", "Story visibility depends on the connected API; Meta Graph Business Discovery does not provide other accounts' Stories."],
    highlights: ["Instagram Highlights Viewer", "Highlights appear only when the connected API returns them; they are not available through Meta Graph Business Discovery."],
    reposts: ["Instagram Reposts", "Reposts are shown only if the connected API supplies them; this integration does not currently return repost data."],
    };
    $$(".tool-tabs [data-global-tab]").forEach((link) => {
    link.addEventListener("click", (event) => {
      const tab = link.dataset.globalTab;
      if (tab === "downloader") return;
      event.preventDefault();
      const copy = toolCopy[tab];
      if (!copy) return;
      try {
        sessionStorage.setItem("isg.initialTab", tab === "post" ? "posts" : tab);
      } catch (_) {
        /* Session storage can be disabled. */
      }
      const title = $(".hero-title");
      const description = $(".hero-sub");
      if (title) title.textContent = copy[0];
      if (description) description.textContent = copy[1];
      $$(".tool-tabs a").forEach((item) => item.removeAttribute("aria-current"));
      link.setAttribute("aria-current", "page");
      form?.scrollIntoView({ behavior: "smooth", block: "center" });
      $("#search-input")?.focus({ preventScroll: true });
    });
    });
  }

  /* Downloader forms only accept source media URLs supported by the server proxy. */
  $$("[data-downloader-form]").forEach((downloader) => {
    const input = $('input[name="url"]', downloader);
    const button = $("button[type='submit']", downloader);
    const status = $(".downloader-status", downloader);
    const result = $(".downloader-result", downloader);
    downloader.addEventListener("submit", (event) => {
      event.preventDefault();
      result.textContent = "";
      result.hidden = true;
      if (!input.value.trim()) {
        status.textContent = "Enter a media URL returned by a supported API source.";
        status.classList.add("is-error");
        input.focus();
        return;
      }
      button.disabled = true;
      button.dataset.originalLabel = button.textContent;
      button.innerHTML = '<span class="spinner" aria-hidden="true"></span> Checking';
      status.classList.remove("is-error");
      window.setTimeout(() => {
        button.disabled = false;
        button.textContent = button.dataset.originalLabel;
        if (!safeUrl(input.value.trim())) {
          status.textContent = "This URL is not a supported HTTPS Instagram or Facebook CDN media URL. Instagram post links are not resolved here.";
          status.classList.add("is-error");
          return;
        }
        status.textContent = "Supported media URL format. The source must still permit access for preview or download.";
        const isVideoTool = /video|reels|story/i.test(downloader.querySelector("h3").textContent);
        const preview = isVideoTool ? document.createElement("video") : document.createElement("img");
        preview.controls = isVideoTool;
        preview.alt = isVideoTool ? "" : "Media preview";
        preview.loading = "lazy";
        preview.referrerPolicy = "no-referrer";
        preview.addEventListener("error", () => {
          status.textContent = "The source did not provide a preview. Its URL may have expired or access may be restricted.";
          status.classList.add("is-error");
          preview.remove();
        }, { once: true });
        result.appendChild(preview);
        const revealDownload = () => {
          if (!preview.isConnected || $(".media-download", result)) return;
          const download = document.createElement("a");
          download.className = "btn btn-ghost media-download";
          download.href = proxyUrl(input.value.trim(), "instagram-media");
          download.textContent = "Download media";
          result.appendChild(download);
        };
        preview.addEventListener(isVideoTool ? "loadedmetadata" : "load", revealDownload, { once: true });
        result.hidden = false;
        preview.src = input.value.trim();
      }, 160);
    });
  });

  /* Show installation UI only when the browser supplies a real install prompt. */
  let installPrompt = null;
  window.addEventListener("beforeinstallprompt", (event) => {
    event.preventDefault();
    installPrompt = event;
    const section = $("#add-home-screen");
    if (section) section.hidden = false;
  });
  $("#install-app")?.addEventListener("click", async () => {
    if (!installPrompt) return;
    await installPrompt.prompt();
    installPrompt = null;
    const section = $("#add-home-screen");
    if (section) section.hidden = true;
  });
  window.addEventListener("appinstalled", () => {
    const section = $("#add-home-screen");
    if (section) section.hidden = true;
    installPrompt = null;
  });

  /* Recent lookups stay in this browser only. */
  const profileMeta = $('meta[name="isg-profile"]');
  if (profileMeta) {
    const name = (profileMeta.getAttribute("content") || "").toLowerCase();
    if (/^[a-z0-9._]{1,30}$/i.test(name)) {
      try {
        const recent = JSON.parse(localStorage.getItem("isg.recent") || "[]");
        localStorage.setItem("isg.recent", JSON.stringify([name, ...recent.filter((item) => item !== name)].slice(0, 8)));
      } catch (_) {
        /* Browser storage can be disabled. */
      }
  }
  }

  const recentBox = $("#recent-lookups");
  if (recentBox) {
  const list = $("#recent-list");
  const readRecent = () => {
    try {
      const recent = JSON.parse(localStorage.getItem("isg.recent") || "[]");
      return Array.isArray(recent)
        ? recent.filter((name) => typeof name === "string" && /^[a-z0-9._]{1,30}$/i.test(name))
        : [];
    } catch (_) {
      return [];
    }
  };
  const renderRecent = () => {
    list.textContent = "";
    readRecent().forEach((name) => {
      const link = document.createElement("a");
      link.className = "chip";
      link.href = `/${encodeURIComponent(name)}/`;
      link.textContent = `@${name}`;
      list.appendChild(link);
    });
    recentBox.hidden = !list.childElementCount;
  };
  $("#recent-clear")?.addEventListener("click", () => {
    try {
      localStorage.removeItem("isg.recent");
    } catch (_) {
      /* Browser storage can be disabled. */
    }
    renderRecent();
  });
  renderRecent();
  }
})();
