/* BC Store — Interaksi katalog (pencarian, filter, sortir, galeri, modal QRIS, salin SHA-256) */
(function () {
  'use strict';

  function init() {
    /* ---------------- Tema terang / gelap ---------------- */
    var themeBtn = document.getElementById('theme-toggle');
    var themeMeta = document.getElementById('meta-theme-color');

    function syncThemeUi(light) {
      if (themeBtn) {
        themeBtn.setAttribute('aria-checked', light ? 'true' : 'false');
        themeBtn.setAttribute('title', light ? 'Ganti ke versi gelap' : 'Ganti ke versi terang');
      }
      if (themeMeta) themeMeta.setAttribute('content', light ? '#E9E5DD' : '#0B1120');
    }

    function setTheme(light, persist) {
      if (light) {
        document.documentElement.setAttribute('data-theme', 'light');
      } else {
        document.documentElement.removeAttribute('data-theme');
      }
      syncThemeUi(light);
      if (persist) {
        try { localStorage.setItem('bcstore-theme', light ? 'light' : 'dark'); } catch (e) { /* abaikan */ }
      }
    }

    syncThemeUi(document.documentElement.getAttribute('data-theme') === 'light');

    if (themeBtn) {
      var track = themeBtn.querySelector('.theme-switch-track');
      var knob = themeBtn.querySelector('.theme-switch-knob');
      var drag = null;
      var lastPointerUp = 0;

      function currentIsLight() {
        return document.documentElement.getAttribute('data-theme') === 'light';
      }

      function toggleTheme() {
        setTheme(!currentIsLight(), true);
      }

      function getTravel() {
        if (!track || !knob) return 32;
        return Math.max(0, track.clientWidth - 6 - knob.offsetWidth);
      }

      // Klik dari keyboard (Enter/Spasi) atau browser tanpa pointer events.
      // Klik dari sentuhan/mouse ditangani di pointerup agar tidak dobel.
      themeBtn.addEventListener('click', function (ev) {
        if (ev.detail !== 0 && Date.now() - lastPointerUp < 800) return;
        toggleTheme();
      });

      // Dukung geser (drag) tombol, termasuk di layar sentuh.
      themeBtn.addEventListener('pointerdown', function (ev) {
        if (ev.pointerType === 'mouse' && ev.button !== 0) return;
        drag = {
          id: ev.pointerId,
          startX: ev.clientX,
          base: currentIsLight() ? getTravel() : 0,
          moved: false
        };
        try { themeBtn.setPointerCapture(ev.pointerId); } catch (e) { /* abaikan */ }
      });

      themeBtn.addEventListener('pointermove', function (ev) {
        if (!drag || ev.pointerId !== drag.id) return;
        var dx = ev.clientX - drag.startX;
        if (Math.abs(dx) > 3) drag.moved = true;
        var travel = getTravel();
        if (knob) {
          var pos = Math.max(0, Math.min(travel, drag.base + dx));
          knob.style.transition = 'none';
          knob.style.transform = 'translate(' + pos + 'px, -50%)';
        }
      });

      function endDrag(ev) {
        if (!drag || ev.pointerId !== drag.id) return;
        var dx = ev.clientX - drag.startX;
        var wasMoved = drag.moved;
        var base = drag.base;
        drag = null;
        lastPointerUp = Date.now();
        if (knob) {
          knob.style.transition = '';
          knob.style.transform = '';
        }
        if (wasMoved) {
          var travel = getTravel();
          var pos = Math.max(0, Math.min(travel, base + dx));
          setTheme(pos >= travel / 2, true);
        } else {
          toggleTheme();
        }
      }

      themeBtn.addEventListener('pointerup', endDrag);
      themeBtn.addEventListener('pointercancel', function (ev) {
        if (!drag || ev.pointerId !== drag.id) return;
        drag = null;
        lastPointerUp = Date.now();
        if (knob) {
          knob.style.transition = '';
          knob.style.transform = '';
        }
      });
    }

    var searchInput = document.getElementById('store-search');
    var searchClear = document.getElementById('search-clear');
    var sortSelect = document.getElementById('sort-select');
    var chipsBar = document.querySelector('.chips-bar');
    var chips = chipsBar ? Array.prototype.slice.call(chipsBar.querySelectorAll('.chip')) : [];
    var grid = document.getElementById('apps-grid');
    var cards = grid ? Array.prototype.slice.call(grid.querySelectorAll('.app-card')) : [];
    var detailSections = Array.prototype.slice.call(document.querySelectorAll('.app-detail'));
    var detailsContainer = document.getElementById('detail-aplikasi');
    var emptyState = document.getElementById('empty-state');
    var resetBtn = document.getElementById('reset-filter-btn');
    var statusEl = document.getElementById('catalog-status');

    var totalApps = cards.length;
    var orderMap = {};
    cards.forEach(function (c, idx) {
      orderMap[c.getAttribute('data-app-id')] = idx;
    });

    var state = { query: '', category: 'all', sort: 'featured' };
    var selectedDetailId = null;

    function syncSelectedFromHash() {
      var hash = (window.location.hash || '').replace(/^#/, '');
      if (hash.indexOf('app-') === 0) {
        selectedDetailId = hash.slice(4);
      } else if (hash === 'detail-aplikasi' && !selectedDetailId) {
        // Jika pengguna membuka tautan "Detail Aplikasi", tampilkan aplikasi pertama.
        selectedDetailId = cards.length ? cards[0].getAttribute('data-app-id') : null;
      }
    }

    function applyFilters() {
      var visibleMap = {};
      var visibleCount = 0;

      cards.forEach(function (card) {
        var cat = card.getAttribute('data-category') || '';
        var haystack = card.getAttribute('data-search') || '';
        var matchCat = state.category === 'all' || cat === state.category;
        var matchQuery = !state.query || haystack.indexOf(state.query) !== -1;
        var visible = matchCat && matchQuery;
        var id = card.getAttribute('data-app-id');
        visibleMap[id] = visible;
        card.hidden = !visible;
        if (visible) visibleCount++;
      });

      // Tampilkan detail hanya saat diminta (klik Detail / hash #app-...),
      // bukan semua sekaligus di beranda.
      var showDetail = !!(selectedDetailId && visibleMap[selectedDetailId]);
      detailSections.forEach(function (sec) {
        var id = sec.getAttribute('data-app-id');
        sec.hidden = !(showDetail && id === selectedDetailId);
      });

      // Urutkan kartu di dalam grid
      if (grid) {
        var sorted = cards.slice().sort(function (a, b) {
          var idA = a.getAttribute('data-app-id');
          var idB = b.getAttribute('data-app-id');
          if (state.sort === 'newest') {
            return (parseInt(b.getAttribute('data-updated-ts') || '0', 10) - parseInt(a.getAttribute('data-updated-ts') || '0', 10));
          }
          if (state.sort === 'name') {
            var nameA = a.getAttribute('data-name') || '';
            var nameB = b.getAttribute('data-name') || '';
            return nameA.localeCompare(nameB, 'id');
          }
          return (orderMap[idA] || 0) - (orderMap[idB] || 0);
        });
        sorted.forEach(function (c) {
          grid.appendChild(c);
        });
      }

      chips.forEach(function (chip) {
        var active = (chip.getAttribute('data-filter') || 'all') === state.category;
        chip.classList.toggle('is-active', active);
        chip.setAttribute('aria-pressed', active ? 'true' : 'false');
      });

      if (searchClear) searchClear.hidden = !(searchInput && searchInput.value.length > 0);

      if (emptyState) emptyState.hidden = visibleCount > 0;
      if (grid) grid.hidden = visibleCount === 0;
      if (detailsContainer) detailsContainer.hidden = !showDetail;

      if (statusEl) {
        if (!state.query && state.category === 'all') {
          statusEl.textContent = 'Menampilkan semua ' + totalApps + ' aplikasi resmi terbaru — klik Detail untuk info lengkap';
        } else {
          var txt = 'Menampilkan ' + visibleCount + ' dari ' + totalApps + ' aplikasi';
          if (state.category !== 'all') txt += ' di kategori ' + state.category;
          if (state.query) txt += ' yang cocok dengan pencarian';
          statusEl.textContent = txt;
        }
      }
    }

    function resetAllFilters() {
      state.query = '';
      state.category = 'all';
      state.sort = 'featured';
      if (searchInput) searchInput.value = '';
      if (sortSelect) sortSelect.value = 'featured';
      applyFilters();
    }

    if (searchInput) {
      searchInput.addEventListener('input', function () {
        state.query = searchInput.value.trim().toLowerCase();
        applyFilters();
      });
      searchInput.addEventListener('keydown', function (ev) {
        if (ev.key === 'Enter') {
          ev.preventDefault();
          var katalog = document.getElementById('katalog');
          if (katalog) katalog.scrollIntoView({ behavior: 'smooth', block: 'start' });
        }
      });
    }

    if (searchClear) {
      searchClear.addEventListener('click', function () {
        if (searchInput) {
          searchInput.value = '';
          searchInput.focus();
        }
        state.query = '';
        applyFilters();
      });
    }

    if (chipsBar) {
      chipsBar.addEventListener('click', function (ev) {
        var btn = ev.target.closest('.chip');
        if (!btn) return;
        state.category = btn.getAttribute('data-filter') || 'all';
        applyFilters();
      });
    }

    if (sortSelect) {
      sortSelect.addEventListener('change', function () {
        state.sort = sortSelect.value || 'featured';
        applyFilters();
      });
    }

    if (resetBtn) {
      resetBtn.addEventListener('click', function () {
        resetAllFilters();
        if (searchInput) searchInput.focus();
      });
    }

    // Tampilkan detail sebagai popup saat diminta.
    document.addEventListener('click', function (ev) {
      var link = ev.target.closest('a[href^="#app-"]');
      if (!link) return;
      var targetId = link.getAttribute('href').slice(1);
      var appId = targetId.replace(/^app-/, '');
      var target = document.getElementById(targetId);
      if (!target) return;

      var needReset = false;
      // Jika kartu tersembunyi oleh filter, reset filter dulu.
      var card = grid ? grid.querySelector('.app-card[data-app-id="' + appId + '"]') : null;
      if (card && card.hidden) needReset = true;
      if (needReset) resetAllFilters();

      selectedDetailId = appId;
      applyFilters();

      ev.preventDefault();
      if (history && history.pushState) {
        history.pushState(null, '', '#app-' + appId);
      } else {
        window.location.hash = '#app-' + appId;
      }
      openModal(detailsContainer);
      window.requestAnimationFrame(function () {
        if (detailsContainer) detailsContainer.scrollTop = 0;
        var el = document.getElementById(targetId);
        if (el && el.scrollIntoView) {
          // modal content is already at top; keep visible
          el.scrollIntoView({ block: 'start' });
        }
      });
    });

    window.addEventListener('hashchange', function () {
      syncSelectedFromHash();
      applyFilters();
      var h = (window.location.hash || '').replace(/^#/, '');
      if (selectedDetailId && detailsContainer) {
        openModal(detailsContainer);
        var el = document.getElementById('app-' + selectedDetailId);
        if (el) el.scrollIntoView({ block: 'start' });
      } else if (h === 'panduan' || h === 'donasi') {
        var m = document.getElementById(h);
        if (m) openModal(m);
      }
    });

    syncSelectedFromHash();
    applyFilters();
    if (selectedDetailId && detailsContainer) {
      openModal(detailsContainer);
      var initEl = document.getElementById('app-' + selectedDetailId);
      if (initEl) initEl.scrollIntoView({ block: 'start' });
    } else {
      var initHash = (window.location.hash || '').replace(/^#/, '');
      if (initHash === 'panduan' || initHash === 'donasi') {
        var initModal = document.getElementById(initHash);
        if (initModal) openModal(initModal);
      }
    }

    /* ---------------- Modal umum ---------------- */
    var activeModal = null;
    var lastFocused = null;

    function openModal(modal) {
      if (!modal) return;
      if (activeModal && activeModal !== modal) {
        activeModal.hidden = true;
        if (activeModal.id === 'detail-aplikasi') { selectedDetailId = null; applyFilters(); }
      }
      lastFocused = document.activeElement;
      modal.hidden = false;
      activeModal = modal;
      document.body.classList.add('modal-open');
      var focusTarget = modal.querySelector('[data-close-modal]');
      if (focusTarget && focusTarget.focus) focusTarget.focus();
    }

    function closeModal(modal) {
      if (!modal) return;
      modal.hidden = true;
      if (activeModal === modal) activeModal = null;
      document.body.classList.remove('modal-open');
      if (modal.id === 'detail-aplikasi') {
        selectedDetailId = null;
        if (history && history.pushState) {
          history.pushState(null, '', window.location.pathname + window.location.search);
        }
        applyFilters();
      } else if (modal.id === 'panduan' || modal.id === 'donasi') {
        if (history && history.pushState) {
          history.pushState(null, '', window.location.pathname + window.location.search);
        }
      }
      if (lastFocused && typeof lastFocused.focus === 'function') {
        try { lastFocused.focus(); } catch (e) { /* abaikan */ }
      }
    }

    document.addEventListener('click', function (ev) {
      var openQrisBtn = ev.target.closest('[data-open-qris]');
      if (openQrisBtn) {
        openModal(document.getElementById('qris-modal'));
        return;
      }
      var closeBtn = ev.target.closest('[data-close-modal]');
      if (closeBtn) {
        closeModal(closeBtn.closest('.modal'));
      }
    });

    // Buka Panduan / Donasi sebagai popup
    document.addEventListener('click', function (ev) {
      var a = ev.target.closest('a[href="#panduan"], a[href="#donasi"]');
      if (!a) return;
      var id = a.getAttribute('href').slice(1);
      var modal = document.getElementById(id);
      if (!modal) return;
      ev.preventDefault();
      openModal(modal);
      if (history && history.pushState) {
        history.pushState(null, '', '#' + id);
      }
    });

    document.addEventListener('keydown', function (ev) {
      if (ev.key === 'Escape' && activeModal) {
        closeModal(activeModal);
        return;
      }
      if (activeModal && activeModal.id === 'lightbox-modal') {
        if (ev.key === 'ArrowLeft') {
          ev.preventDefault();
          stepLightbox(-1);
        } else if (ev.key === 'ArrowRight') {
          ev.preventDefault();
          stepLightbox(1);
        }
      }
      // Jaga fokus tetap di dalam modal saat Tab ditekan
      if (ev.key === 'Tab' && activeModal) {
        var focusables = activeModal.querySelectorAll('button:not([hidden]), a[href], [tabindex]:not([tabindex="-1"])');
        focusables = Array.prototype.filter.call(focusables, function (el) {
          return el.offsetParent !== null || el.classList.contains('lightbox-arrow') || el.classList.contains('lightbox-close');
        });
        if (!focusables.length) return;
        var first = focusables[0];
        var last = focusables[focusables.length - 1];
        if (ev.shiftKey && document.activeElement === first) {
          ev.preventDefault();
          last.focus();
        } else if (!ev.shiftKey && document.activeElement === last) {
          ev.preventDefault();
          first.focus();
        }
      }
    });

    /* ---------------- Galeri scroll ---------------- */
    document.addEventListener('click', function (ev) {
      var prev = ev.target.closest('[data-gallery-prev]');
      var next = ev.target.closest('[data-gallery-next]');
      if (!prev && !next) return;
      var gallery = (prev || next).closest('[data-gallery]');
      if (!gallery) return;
      var track = gallery.querySelector('[data-gallery-track]');
      if (!track) return;
      var firstShot = track.querySelector('.shot-item');
      var step = firstShot ? firstShot.getBoundingClientRect().width + 16 : track.clientWidth * 0.85;
      track.scrollBy({ left: next ? step : -step, behavior: 'smooth' });
    });

    /* ---------------- Lightbox ---------------- */
    var lightboxModal = document.getElementById('lightbox-modal');
    var lbImg = document.getElementById('lightbox-img');
    var lbCaption = document.getElementById('lightbox-caption');
    var lbPrevBtn = document.getElementById('lightbox-prev');
    var lbNextBtn = document.getElementById('lightbox-next');
    var lbItems = [];
    var lbIndex = 0;

    function updateLightbox() {
      if (!lbItems.length || !lbImg) return;
      var item = lbItems[lbIndex];
      lbImg.src = item.src;
      lbImg.alt = item.alt;
      if (lbCaption) {
        var counter = (lbIndex + 1) + ' / ' + lbItems.length;
        lbCaption.textContent = item.alt ? counter + ' — ' + item.alt : counter;
      }
      var single = lbItems.length <= 1;
      if (lbPrevBtn) lbPrevBtn.hidden = single;
      if (lbNextBtn) lbNextBtn.hidden = single;
    }

    function stepLightbox(delta) {
      if (lbItems.length <= 1) return;
      lbIndex = (lbIndex + delta + lbItems.length) % lbItems.length;
      updateLightbox();
    }

    document.addEventListener('click', function (ev) {
      var shot = ev.target.closest('.shot-item');
      if (!shot) return;
      var gallery = shot.closest('[data-gallery]');
      var shots = gallery ? Array.prototype.slice.call(gallery.querySelectorAll('.shot-item')) : [shot];
      lbItems = shots.map(function (s) {
        return {
          src: s.getAttribute('data-lightbox-src') || (s.querySelector('img') ? s.querySelector('img').src : ''),
          alt: s.getAttribute('data-lightbox-alt') || ''
        };
      });
      lbIndex = Math.max(0, shots.indexOf(shot));
      updateLightbox();
      openModal(lightboxModal);
    });

    if (lbPrevBtn) lbPrevBtn.addEventListener('click', function () { stepLightbox(-1); });
    if (lbNextBtn) lbNextBtn.addEventListener('click', function () { stepLightbox(1); });

    // Dukungan geser (swipe) di layar sentuh pada lightbox
    var touchStartX = 0;
    if (lightboxModal) {
      lightboxModal.addEventListener('touchstart', function (ev) {
        if (ev.touches && ev.touches.length === 1) {
          touchStartX = ev.touches[0].clientX;
        }
      }, { passive: true });
      lightboxModal.addEventListener('touchend', function (ev) {
        if (!ev.changedTouches || !ev.changedTouches.length) return;
        var dx = ev.changedTouches[0].clientX - touchStartX;
        if (Math.abs(dx) > 50) {
          stepLightbox(dx < 0 ? 1 : -1);
        }
      }, { passive: true });
    }

    /* ---------------- Salin SHA-256 + Toast ---------------- */
    var toast = document.getElementById('toast');
    var toastTimer = null;

    function showToast(message) {
      if (!toast) return;
      toast.textContent = message;
      toast.hidden = false;
      if (toastTimer) window.clearTimeout(toastTimer);
      toastTimer = window.setTimeout(function () {
        toast.hidden = true;
      }, 2600);
    }

    function fallbackCopy(text, done) {
      var ta = document.createElement('textarea');
      ta.value = text;
      ta.setAttribute('readonly', '');
      ta.style.position = 'fixed';
      ta.style.top = '-9999px';
      ta.style.opacity = '0';
      document.body.appendChild(ta);
      ta.select();
      try {
        var ok = document.execCommand('copy');
        done(ok);
      } catch (e) {
        done(false);
      }
      document.body.removeChild(ta);
    }

    document.addEventListener('click', function (ev) {
      var btn = ev.target.closest('[data-copy]');
      if (!btn) return;
      var text = btn.getAttribute('data-copy') || '';
      if (!text) return;

      function onCopied(ok) {
        if (ok) {
          showToast('Kode SHA-256 berhasil disalin');
          var label = btn.querySelector('span');
          if (label) {
            var old = label.textContent;
            label.textContent = 'Tersalin!';
            window.setTimeout(function () { label.textContent = old; }, 2000);
          }
        } else {
          showToast('Gagal menyalin otomatis — blok kode SHA-256 lalu salin manual');
        }
      }

      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(text).then(function () {
          onCopied(true);
        }).catch(function () {
          fallbackCopy(text, onCopied);
        });
      } else {
        fallbackCopy(text, onCopied);
      }
    });
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();
