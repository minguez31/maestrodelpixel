/* Script unificado y seguro (CSP script-src 'self', cero JS inline) — Maestro del Pixel */
(function () {
  'use strict';

  function escH(s) {
    return String(s || '')
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }

  function escT(s) {
    return String(s || '')
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;');
  }

  // Fallback global limpio para portadas rotas (sin usar onerror inline)
  document.addEventListener(
    'error',
    function (ev) {
      var img = ev.target;
      if (!img || img.tagName !== 'IMG') return;
      var fallback = img.getAttribute('data-fallback');
      if (fallback && img.src !== fallback) {
        img.removeAttribute('data-fallback');
        img.src = fallback;
      }
    },
    true
  );

  // Enlace suave "Subir"
  var topLink = document.getElementById('backToTopLink');
  if (topLink) {
    topLink.addEventListener('click', function (ev) {
      ev.preventDefault();
      window.scrollTo({ top: 0, behavior: 'smooth' });
    });
  }

  // Auto-redirección en 404 si la ruta termina con %20 o espacio
  if (document.body && document.body.getAttribute('data-page') === '404') {
    var p = window.location.pathname || '';
    var targetHome = document.body.getAttribute('data-home') || '/';
    if (/(%20|\s)+$/i.test(p)) {
      window.location.replace(targetHome);
      return;
    }
  }

  // Botón copiar enlace en ficha de artículo
  var copyReviewBtn = document.getElementById('copyReviewUrlBtn');
  if (copyReviewBtn && navigator.clipboard) {
    copyReviewBtn.addEventListener('click', function () {
      var url = copyReviewBtn.getAttribute('data-url') || window.location.href;
      navigator.clipboard.writeText(url).then(function () {
        var old = copyReviewBtn.textContent;
        copyReviewBtn.textContent = '✓ ¡Enlace copiado!';
        setTimeout(function () {
          copyReviewBtn.textContent = old;
        }, 2200);
      });
    });
  }

  // Botón copiar correo en estudios.html
  var copyEmailBtn = document.getElementById('copyEmailBtn');
  if (copyEmailBtn && navigator.clipboard) {
    copyEmailBtn.addEventListener('click', function () {
      var email = copyEmailBtn.getAttribute('data-email') || 'maestrodelpixel@gmail.com';
      navigator.clipboard.writeText(email).then(function () {
        copyEmailBtn.textContent = '✓ ¡Copiado!';
        setTimeout(function () {
          copyEmailBtn.textContent = '📋 Copiar correo';
        }, 2200);
      });
    });
  }

  // Formulario AJAX en estudios.html con honeypot + cooldown anti-spam
  var form = document.getElementById('devSubmissionForm');
  if (form) {
    var alertBox = document.getElementById('formAlert');
    var submitBtn = document.getElementById('submitBtn');
    var lastSubmitTs = 0;

    function showAlert(kind, htmlMsg) {
      alertBox.className = 'form-alert show ' + kind;
      alertBox.innerHTML = htmlMsg;
    }

    form.addEventListener('submit', async function (e) {
      e.preventDefault();
      if (form.elements['_honey'] && form.elements['_honey'].value) return;

      var now = Date.now();
      if (now - lastSubmitTs < 15000) {
        showAlert('info', 'Espera unos segundos antes de volver a enviar otro mensaje.');
        return;
      }

      var game = (form.elements['juego'].value || '').trim().slice(0, 120);
      var replyTo = (form.elements['_replyto'].value || '').trim().slice(0, 140);
      var studio = (form.elements['estudio'].value || '').trim().slice(0, 120);
      var steamUrl = (form.elements['steam_url'].value || '').trim().slice(0, 220);
      var delivery = form.elements['modalidad'].value;
      var msg = (form.elements['mensaje'].value || '').trim().slice(0, 3000);

      if (!game || !replyTo || !studio || !msg) {
        showAlert('error', 'Por favor, completa todos los campos obligatorios.');
        return;
      }

      submitBtn.disabled = true;
      var prevBtnTxt = submitBtn.textContent;
      submitBtn.textContent = 'Enviando solicitud...';
      showAlert('info', 'Enviando mensaje directamente a Maestro del Pixel...');

      var payload = {
        _subject: '[Web Maestro del Pixel] ' + game + ' — ' + studio,
        _replyto: replyTo,
        _template: 'table',
        _honey: '',
        email: replyTo,
        juego: game,
        estudio: studio,
        steam_url: steamUrl || 'No indicado',
        modalidad: delivery,
        mensaje: msg
      };

      try {
        var res = await fetch('https://formsubmit.co/ajax/maestrodelpixel@gmail.com', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
          body: JSON.stringify(payload)
        });
        var data = await res.json().catch(function () {
          return {};
        });
        var okFlag = res.ok && (data.success === true || data.success === 'true');
        if (okFlag) {
          lastSubmitTs = Date.now();
          showAlert(
            'success',
            '<strong>✅ ¡Propuesta enviada con éxito!</strong> Hemos recibido la ficha de <strong>' +
              escT(game) +
              '</strong>. Te responderemos a <strong>' +
              escT(replyTo) +
              '</strong> en cuanto la revisemos.'
          );
          form.reset();
        } else {
          throw new Error(data.message || 'HTTP ' + res.status);
        }
      } catch (err) {
        var summary =
          'Título: ' +
          game +
          '\nEstudio: ' +
          studio +
          '\nContacto: ' +
          replyTo +
          '\nSteam: ' +
          (steamUrl || '-') +
          '\nModalidad: ' +
          delivery +
          '\n\n' +
          msg;
        var mailHref =
          'mailto:maestrodelpixel@gmail.com?subject=' +
          encodeURIComponent('[Review Submission] ' + game) +
          '&body=' +
          encodeURIComponent(summary);
        showAlert(
          'error',
          '<strong>No se pudo completar el envío automático en este momento</strong> (' +
            escT((err && err.message) || 'bloqueo de red/navegador') +
            '). Por favor, escríbenos directamente a <strong>maestrodelpixel@gmail.com</strong> o usa el respaldo:<br>' +
            '<div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:8px;">' +
            '<button type="button" id="copyFallbackBtn" class="btn btn-amber btn-sm">📋 Copiar texto completo</button>' +
            '<a class="btn btn-ghost btn-sm" href="' +
            escH(mailHref) +
            '">Abrir cliente de correo</a></div>'
        );
        var fb = document.getElementById('copyFallbackBtn');
        if (fb && navigator.clipboard) {
          fb.addEventListener('click', function () {
            navigator.clipboard.writeText(summary).then(function () {
              fb.textContent = '✓ Texto copiado';
            });
          });
        }
      } finally {
        submitBtn.disabled = false;
        submitBtn.textContent = prevBtnTxt;
      }
    });
  }

  // Catálogo interactivo en portada (index.html)
  var grid = document.getElementById('grid');
  var qInput = document.getElementById('qInput');
  if (grid && qInput) {
    var allItems = [];
    var state = { q: '', mode: 'editorial', tag: '', sort: 'editorial', limit: 24 };
    var countEl = document.getElementById('resultsCount');
    var moreBtn = document.getElementById('loadMoreBtn');
    var clearBtn = document.getElementById('clearFiltersBtn');
    var sortSelect = document.getElementById('sortSelect');

    function renderCatalog() {
      var q = state.q.trim().toLowerCase();
      var hasFilter = Boolean(q || state.mode !== 'editorial' || state.tag);
      if (clearBtn) clearBtn.style.display = hasFilter ? 'inline-flex' : 'none';

      var list = allItems.filter(function (it) {
        if (!/^\d+$/.test(String(it.appid || ''))) return false;
        if (state.mode === 'editorial' && !it.ed_pick) return false;
        if (state.mode === 'full' && !it.has_full) return false;
        if (state.mode === 'top' && (it.helpful || 0) + (it.awards || 0) <= 0) return false;
        if (state.tag && (it.tags || []).indexOf(state.tag) === -1) return false;
        if (q) {
          var hay = (
            it.title +
            ' ' +
            (it.devs || []).join(' ') +
            ' ' +
            (it.tags || []).join(' ') +
            ' ' +
            (it.excerpt || '')
          ).toLowerCase();
          if (hay.indexOf(q) === -1) return false;
        }
        return true;
      });

      if (state.sort === 'rating') {
        list.sort(function (a, b) {
          return (b.avg_stars || 0) - (a.avg_stars || 0) || (b.helpful || 0) - (a.helpful || 0) || a.order_idx - b.order_idx;
        });
      } else if (state.sort === 'helpful') {
        list.sort(function (a, b) {
          return (
            ((b.helpful || 0) * 2 + (b.awards || 0) * 3 + (b.funny || 0)) -
              ((a.helpful || 0) * 2 + (a.awards || 0) * 3 + (a.funny || 0)) ||
            a.order_idx - b.order_idx
          );
        });
      } else if (state.sort === 'recent') {
        list.sort(function (a, b) {
          return a.order_idx - b.order_idx;
        });
      } else {
        list.sort(function (a, b) {
          return (b.ed_rank || 0) - (a.ed_rank || 0) || a.order_idx - b.order_idx;
        });
      }

      if (countEl) countEl.textContent = 'Mostrando ' + Math.min(state.limit, list.length) + ' de ' + list.length + ' títulos';
      var slice = list.slice(0, state.limit);

      grid.innerHTML = slice
        .map(function (it) {
          var aid = String(it.appid);
          var vCls = it.verdict.indexOf('No ') !== -1 ? 'verdict-norec' : it.verdict.indexOf('Inform') !== -1 ? 'verdict-info' : 'verdict-rec';
          var scoreBadge = it.avg_stars ? '<span class="card-score">★ ' + Number(it.avg_stars).toFixed(1) + '</span>' : '';
          var devStr = it.devs && it.devs.length ? it.devs[0] : 'Estudio Indie';
          var tagsHtml = (it.tags || [])
            .slice(0, 3)
            .map(function (t) {
              return '<span class="tag-pill">' + escH(t) + '</span>';
            })
            .join('');
          var miniStat =
            it.helpful > 0
              ? '👍 ' + it.helpful + ' útiles'
              : it.release_year
              ? '🗓️ ' + escH(it.release_year)
              : it.has_full
              ? 'Análisis completo'
              : 'Ficha Steam';
          var fallbackImg = 'https://shared.fastly.steamstatic.com/store_item_assets/steam/apps/' + aid + '/header.jpg';

          return (
            '<article class="card">' +
            '<div class="card-media">' +
            '<a href="juego/' +
            aid +
            '.html"><img src="' +
            escH(it.header_img) +
            '" data-fallback="' +
            escH(fallbackImg) +
            '" alt="' +
            escH(it.title) +
            '" loading="lazy"></a>' +
            '<span class="card-verdict ' +
            vCls +
            '">' +
            escH(it.verdict) +
            '</span>' +
            scoreBadge +
            '</div>' +
            '<div class="card-body">' +
            '<h3 class="card-title"><a href="juego/' +
            aid +
            '.html">' +
            escH(it.title) +
            '</a></h3>' +
            '<div class="card-sub"><span>🏢 ' +
            escH(devStr) +
            '</span></div>' +
            '<p class="card-desc">' +
            escH(it.excerpt) +
            '</p>' +
            '<div class="tags-row">' +
            tagsHtml +
            '</div>' +
            '<div class="card-foot"><span class="stat-mini">' +
            miniStat +
            '</span><a href="juego/' +
            aid +
            '.html">' +
            (it.has_full ? 'Leer análisis &rarr;' : 'Ver ficha &rarr;') +
            '</a></div>' +
            '</div></article>'
          );
        })
        .join('');

      if (moreBtn) moreBtn.style.display = list.length > state.limit ? 'inline-flex' : 'none';
    }

    qInput.addEventListener('input', function (e) {
      state.q = e.target.value;
      state.limit = 24;
      renderCatalog();
    });
    if (sortSelect) {
      sortSelect.addEventListener('change', function (e) {
        state.sort = e.target.value;
        renderCatalog();
      });
    }
    if (moreBtn) {
      moreBtn.addEventListener('click', function () {
        state.limit += 24;
        renderCatalog();
      });
    }
    if (clearBtn) {
      clearBtn.addEventListener('click', function () {
        state = { q: '', mode: 'editorial', tag: '', sort: 'editorial', limit: 24 };
        qInput.value = '';
        if (sortSelect) sortSelect.value = 'editorial';
        document.querySelectorAll('#modeChips .chip').forEach(function (x, idx) {
          x.classList.toggle('active', idx === 0);
        });
        document.querySelectorAll('#tagChips .chip').forEach(function (x, idx) {
          x.classList.toggle('active', idx === 0);
        });
        renderCatalog();
      });
    }

    document.querySelectorAll('#modeChips .chip').forEach(function (btn) {
      btn.addEventListener('click', function () {
        document.querySelectorAll('#modeChips .chip').forEach(function (x) {
          x.classList.remove('active');
        });
        btn.classList.add('active');
        state.mode = btn.getAttribute('data-mode') || 'editorial';
        state.limit = 24;
        renderCatalog();
      });
    });

    document.querySelectorAll('#tagChips .chip').forEach(function (btn) {
      btn.addEventListener('click', function () {
        document.querySelectorAll('#tagChips .chip').forEach(function (x) {
          x.classList.remove('active');
        });
        btn.classList.add('active');
        state.tag = btn.getAttribute('data-tag') || '';
        state.limit = 24;
        renderCatalog();
      });
    });

    fetch('data/reviews.json')
      .then(function (r) {
        return r.json();
      })
      .then(function (data) {
        allItems = data.items || [];
        var sp = new URLSearchParams(window.location.search);
        var qParam = (sp.get('q') || '').trim();
        var tagParam = (sp.get('tag') || '').trim();
        if (qParam) {
          state.q = qParam;
          qInput.value = qParam;
          state.mode = 'all';
          document.querySelectorAll('#modeChips .chip').forEach(function (x) {
            x.classList.toggle('active', x.getAttribute('data-mode') === 'all');
          });
        }
        if (tagParam) {
          state.tag = tagParam;
          var matchedChip = Array.prototype.find.call(document.querySelectorAll('#tagChips .chip'), function (x) {
            return x.getAttribute('data-tag') === tagParam;
          });
          if (matchedChip) {
            document.querySelectorAll('#tagChips .chip').forEach(function (x) {
              x.classList.remove('active');
            });
            matchedChip.classList.add('active');
          }
          state.mode = 'all';
          document.querySelectorAll('#modeChips .chip').forEach(function (x) {
            x.classList.toggle('active', x.getAttribute('data-mode') === 'all');
          });
        }
        renderCatalog();
      })
      .catch(function () {
        if (countEl && !grid.children.length) countEl.textContent = 'Error cargando catálogo dinámico.';
      });
  }
})();
