/* ============================================
   rsplotlib 教程 · 交互行为
   - 主题切换（深色 / 浅色）
   - 侧边栏导航高亮
   - 标签页切换
   - 复制代码
   - 返回顶部
   - 快捷键
   - 移动端侧边栏
   ============================================ */

(function () {
  'use strict';

  /* ---------- 主题切换 ---------- */
  const THEME_KEY = 'rsplotlib-theme';
  const themeToggle = document.getElementById('themeToggle');
  const root = document.documentElement;

  function applyTheme(theme) {
    root.setAttribute('data-theme', theme);
    try {
      localStorage.setItem(THEME_KEY, theme);
    } catch (e) {}
  }

  function initTheme() {
    let saved = null;
    try {
      saved = localStorage.getItem(THEME_KEY);
    } catch (e) {}
    if (saved === 'light' || saved === 'dark') {
      applyTheme(saved);
    } else if (window.matchMedia && window.matchMedia('(prefers-color-scheme: light)').matches) {
      applyTheme('light');
    } else {
      applyTheme('dark');
    }
  }

  if (themeToggle) {
    themeToggle.addEventListener('click', () => {
      const current = root.getAttribute('data-theme') || 'dark';
      applyTheme(current === 'dark' ? 'light' : 'dark');
    });
  }

  initTheme();

  /* ---------- 标签页切换 ---------- */
  document.querySelectorAll('.tabs').forEach((tabGroup) => {
    const buttons = tabGroup.querySelectorAll('.tab-btn');
    const panels = tabGroup.querySelectorAll('.tab-panel');

    buttons.forEach((btn) => {
      btn.addEventListener('click', () => {
        const target = btn.getAttribute('data-tab');

        buttons.forEach((b) => b.classList.toggle('active', b === btn));
        panels.forEach((p) => p.classList.toggle('active', p.getAttribute('data-tab') === target));
      });
    });
  });

  /* ---------- 图表变体画廊：点击打开源码详情页（2026-12-21） ---------- */
  // 图表变体分组（sec-16..26）每章 variant-grid 的图片 → 新标签页打开
  // variant_source.html?img=<文件名>&ch=<章id>，详情页展示大图 + 生成源码。
  // 委托绑定：图片元素多（311+），逐个绑事件浪费；且 variant_source.html 不存在
  // 时点击无副作用，不需要额外校验。
  document.addEventListener('click', (e) => {
    const img = e.target.closest('.variant-cell img');
    if (!img) return;
    e.preventDefault();
    const cell = img.closest('.variant-cell');
    const page = img.closest('.page');
    const ch = page ? page.getAttribute('data-ch') : '';
    // src 可能是 URL 编码（中文文件名如 plot_00_基础.png → %E5%9F%BA...）
    // variant_source.html 用 URLSearchParams 读取，这里传解码后的文件名
    const fileName = decodeURIComponent(img.getAttribute('src').split('/').pop());
    const url = `variant_source.html?img=${encodeURIComponent(fileName)}&ch=${encodeURIComponent(ch)}`;
    window.open(url, '_blank', 'noopener');
  });

  // 键盘可达性：variant-cell 图片加 tabindex + role + title，支持 Enter/Space 打开
  document.querySelectorAll('.variant-cell img').forEach((img) => {
    img.setAttribute('tabindex', '0');
    img.setAttribute('role', 'link');
    img.setAttribute('title', '点击查看生成源码');
    img.addEventListener('keydown', (e) => {
      if (e.key === 'Enter' || e.key === ' ') {
        e.preventDefault();
        img.click();  // 触发上面的委托 click
      }
    });
  });

  /* ---------- 复制代码 ---------- */
  document.querySelectorAll('[data-copy]').forEach((btn) => {
    btn.addEventListener('click', async (e) => {
      e.preventDefault();
      const card = btn.closest('.code-card');
      const code = card ? card.querySelector('pre code') : null;
      if (!code) return;

      try {
        await navigator.clipboard.writeText(code.textContent);
        const original = btn.textContent;
        btn.textContent = '已复制';
        btn.classList.add('copied');
        setTimeout(() => {
          btn.textContent = original;
          btn.classList.remove('copied');
        }, 1800);
      } catch (err) {
        // 后备方案：选中文本
        const range = document.createRange();
        range.selectNode(code);
        const selection = window.getSelection();
        selection.removeAllRanges();
        selection.addRange(range);
        try {
          document.execCommand('copy');
          btn.textContent = '已复制';
          setTimeout(() => { btn.textContent = '复制'; }, 1800);
        } catch (e2) {
          btn.textContent = '复制失败';
        }
        selection.removeAllRanges();
      }
    });
  });

  /* ---------- 章节分页（2026-12-20——按章分页，hash 定位，上一章/下一章） ---------- */
  const pages = Array.from(document.querySelectorAll('.page'));
  const tocLinks = document.querySelectorAll('.toc-link');
  const pageOrder = pages.map((p) => p.getAttribute('data-ch'));  // DOM 顺序即章节顺序
  let currentPageIdx = 0;

  const pageIndicator = document.getElementById('pageIndicator');
  const prevBtn = document.getElementById('prevPage');
  const nextBtn = document.getElementById('nextPage');

  function showPage(idx, updateHash = true) {
    if (idx < 0 || idx >= pages.length) return;
    currentPageIdx = idx;
    const ch = pageOrder[idx];
    // 切换页面可见性
    pages.forEach((p) => p.classList.toggle('active', p.getAttribute('data-ch') === ch));
    // 侧边栏高亮
    tocLinks.forEach((l) => l.classList.toggle('active', l.getAttribute('data-ch') === ch));
    // 页码指示
    if (pageIndicator) pageIndicator.textContent = `${idx + 1} / ${pages.length}`;
    // 按钮禁用态
    if (prevBtn) prevBtn.disabled = idx === 0;
    if (nextBtn) nextBtn.disabled = idx === pages.length - 1;
    // URL hash 定位（方便分享/刷新恢复）
    if (updateHash) {
      history.replaceState(null, '', `#${ch}`);
    }
    // 滚动到顶部（章节切换后阅读起点）
    window.scrollTo({ top: 0, behavior: 'auto' });
  }

  // 2026-12-20：暴露 showPage 供搜索跳转使用（搜索匹配章节后切页）
  window.__rsplotShowPage = showPage;

  /* ---------- 速查表跳转（2026-12-20——data-jump 委托：切章 + 滚动定位到示例代码/图片） ---------- */
  // 速查表链接（API 名/排错条目/场景条目）点击 → 切到目标章节页 + 滚动到首个代码卡/图。
  // 分页结构下普通 #hash 锚点无效（目标章节可能未激活）——必须切页后再滚动。
  document.addEventListener('click', (e) => {
    const link = e.target.closest('a.jump-link');
    if (!link) return;
    e.preventDefault();
    const targetCh = link.getAttribute('data-jump');
    if (!targetCh) return;
    const idx = pageOrder.indexOf(targetCh);
    if (idx < 0) return;
    showPage(idx);
    // 切页后滚动到目标章节首个代码卡（示例代码+图片所在）；无代码卡则滚到章顶
    requestAnimationFrame(() => {
      const targetPage = document.querySelector(`.page[data-ch="${targetCh}"]`);
      if (!targetPage) return;
      const firstCard = targetPage.querySelector('.code-card');
      const scrollTarget = firstCard || targetPage;
      // 2026-12-20：instant 立即定位（保证任何环境都到位）+ smooth 视觉过渡双保险——
      // 此前纯 smooth 在虚拟时间/打印等环境动画被跳过导致定位不完成（card.top 仍 1583）。
      scrollTarget.scrollIntoView({ behavior: 'instant', block: 'start' });
      // 高亮反馈：目标代码卡闪一下（search-flash 复用）
      if (firstCard) {
        firstCard.classList.add('search-flash');
        setTimeout(() => firstCard.classList.remove('search-flash'), 1500);
      }
    });
    // 移动端侧边栏自动关闭
    if (window.innerWidth <= 768) {
      document.getElementById('sidebar')?.classList.remove('open');
    }
  });

  // 侧边栏链接点击 → 切换到对应章节页
  tocLinks.forEach((link) => {
    link.addEventListener('click', (e) => {
      e.preventDefault();
      const ch = link.getAttribute('data-ch');
      const idx = pageOrder.indexOf(ch);
      if (idx >= 0) showPage(idx);
      if (window.innerWidth <= 768) {
        document.getElementById('sidebar')?.classList.remove('open');
      }
    });
  });

  // 上一章 / 下一章按钮
  if (prevBtn) prevBtn.addEventListener('click', () => showPage(currentPageIdx - 1));
  if (nextBtn) nextBtn.addEventListener('click', () => showPage(currentPageIdx + 1));

  // 键盘左右箭头翻页（非输入框焦点时）
  document.addEventListener('keydown', (e) => {
    const tag = document.activeElement.tagName;
    if (tag === 'INPUT' || tag === 'TEXTAREA') return;
    if (e.key === 'ArrowLeft' && currentPageIdx > 0) {
      showPage(currentPageIdx - 1);
    } else if (e.key === 'ArrowRight' && currentPageIdx < pages.length - 1) {
      showPage(currentPageIdx + 1);
    }
  });

  // 浏览器前进/后退（hashchange）→ 恢复对应章节页
  window.addEventListener('hashchange', () => {
    const ch = location.hash.replace('#', '');
    const idx = pageOrder.indexOf(ch);
    if (idx >= 0 && idx !== currentPageIdx) showPage(idx, false);
  });

  // 初始页：URL hash 指定章 > 第一章
  const initCh = location.hash.replace('#', '');
  const initIdx = pageOrder.indexOf(initCh);
  showPage(initIdx >= 0 ? initIdx : 0, initIdx < 0);

  /* ---------- 移动端侧边栏切换 ---------- */
  const sidebarToggle = document.getElementById('sidebarToggle');
  const sidebar = document.getElementById('sidebar');
  if (sidebarToggle && sidebar) {
    sidebarToggle.addEventListener('click', () => {
      sidebar.classList.toggle('open');
    });

    // 点击外部关闭
    document.addEventListener('click', (e) => {
      if (window.innerWidth <= 768 &&
          sidebar.classList.contains('open') &&
          !sidebar.contains(e.target) &&
          !sidebarToggle.contains(e.target)) {
        sidebar.classList.remove('open');
      }
    });
  }

  /* ---------- 返回顶部 ---------- */
  const backToTop = document.getElementById('backToTop');
  if (backToTop) {
    const toggleBackToTop = () => {
      const scrollY = window.scrollY || document.documentElement.scrollTop;
      backToTop.classList.toggle('show', scrollY > 600);
    };

    window.addEventListener('scroll', toggleBackToTop, { passive: true });
    toggleBackToTop();

    backToTop.addEventListener('click', () => {
      window.scrollTo({ top: 0, behavior: 'smooth' });
    });
  }

  /* ---------- 阅读进度条（2026-12-20——页面最顶部 3px，随滚动/翻页增长） ---------- */
  const readProgress = document.getElementById('readProgress');
  if (readProgress) {
    const updateProgress = () => {
      // 多源检测：window 滚动（主场景）+ 文档/ body 滚动高度兜底 + 当前页内滚动位置
      let scrollTop = window.scrollY || document.documentElement.scrollTop || document.body.scrollTop || 0;
      let scrollHeight = Math.max(
        document.documentElement.scrollHeight,
        document.body ? document.body.scrollHeight : 0
      ) - Math.max(document.documentElement.clientHeight, window.innerHeight || 0);
      // 分页结构：window 不滚时（内容在 .content 内），按当前页 DOM 位置估算
      if (scrollHeight <= 0) {
        const activePage = document.querySelector('.page.active');
        if (activePage) {
          const rect = activePage.getBoundingClientRect();
          const total = activePage.scrollHeight;
          const visible = Math.max(0, -rect.top);
          scrollHeight = Math.max(total - (window.innerHeight || 0), 1);
          scrollTop = Math.min(visible, scrollHeight);
        }
      }
      const pct = scrollHeight > 0 ? Math.min(100, Math.max(0, (scrollTop / scrollHeight) * 100)) : 0;
      readProgress.style.width = pct + '%';
    };
    window.addEventListener('scroll', updateProgress, { passive: true });
    window.addEventListener('resize', updateProgress, { passive: true });
    // 翻页时刷新（showPage 切章后进度按新页重算）
    const origShowPage = window.__rsplotShowPage;
    if (typeof origShowPage === 'function') {
      window.__rsplotShowPage = function (idx, updateHash) {
        origShowPage(idx, updateHash);
        requestAnimationFrame(updateProgress);
      };
    }
    updateProgress();
    // 初始 + 延迟二次刷新（图片加载后高度稳定）
    setTimeout(updateProgress, 300);
    window.addEventListener('load', updateProgress);
  }

  /* ---------- 演示图淡入（2026-12-20——加载完成 200ms 淡入，克制非炫技） ---------- */
  document.querySelectorAll('.demo-img').forEach((img) => {
    if (img.complete && img.naturalWidth > 0) {
      img.classList.add('loaded');
    } else {
      img.addEventListener('load', () => img.classList.add('loaded'), { once: true });
      img.addEventListener('error', () => img.classList.add('loaded'), { once: true });
    }
  });

  /* ---------- 搜索（2026-12-20 修复：选择器匹配当前 .page/.section 分页结构） ---------- */
  const searchInput = document.getElementById('searchInput');
  if (searchInput) {
    let searchIndex = [];

    // 构建可搜索文本索引：按章节（.page）+ 小节标题（h3.section-title）双粒度。
    // 此前选择器 article.chapter/.api-item 与当前 HTML 结构不匹配 → 索引恒空 → 搜索失效。
    function buildIndex() {
      const items = document.querySelectorAll('.page, h3.section-title');
      searchIndex = Array.from(items).map((el) => ({
        el,
        text: el.textContent.toLowerCase(),
      }));
    }

    buildIndex();

    searchInput.addEventListener('focus', () => {
      if (searchIndex.length === 0) buildIndex();
    });

    let searchTimer = null;
    searchInput.addEventListener('input', (e) => {
      clearTimeout(searchTimer);
      const query = e.target.value.trim().toLowerCase();

      // 重置所有高亮与 flash
      document.querySelectorAll('.search-flash').forEach((el) => el.classList.remove('search-flash'));
      document.querySelectorAll('.toc-link.flash').forEach((l) => l.classList.remove('flash'));

      if (!query) return;

      searchTimer = setTimeout(() => {
        // ① 章节级匹配：标题优先（chapter-title 含查询词），正文回退。
        //    分页结构下滚动无效——须切页到匹配章节。
        let matchedPage = null;
        const allPages = Array.from(document.querySelectorAll('.page'));
        // 标题优先扫描
        for (const p of allPages) {
          const titleEl = p.querySelector('.chapter-title');
          if (titleEl && titleEl.textContent.toLowerCase().includes(query)) {
            matchedPage = p;
            break;
          }
        }
        // 正文回退扫描
        if (!matchedPage) {
          for (const p of allPages) {
            if (p.textContent.toLowerCase().includes(query)) {
              matchedPage = p;
              break;
            }
          }
        }
        if (matchedPage) {
          const ch = matchedPage.getAttribute('data-ch');
          const idx = allPages.findIndex((p) => p.getAttribute('data-ch') === ch);
          if (idx >= 0 && typeof window.__rsplotShowPage === 'function') {
            window.__rsplotShowPage(idx);
          }
          matchedPage.classList.add('search-flash');
          // 侧边栏 TOC 同步 flash
          const tocLink = document.querySelector(`.toc-link[data-ch="${ch}"]`);
          if (tocLink) tocLink.classList.add('flash');
        }

        // ② 小节级匹配：当前页内高亮 + 滚动到首个匹配小节
        const currentActive = document.querySelector('.page.active');
        if (currentActive) {
          let firstSection = null;
          currentActive.querySelectorAll('h3.section-title').forEach((h) => {
            if (h.textContent.toLowerCase().includes(query)) {
              if (!firstSection) firstSection = h;
              h.classList.add('search-flash');
            }
          });
          if (firstSection) {
            firstSection.scrollIntoView({ behavior: 'smooth', block: 'center' });
          }
        }
      }, 200);
    });
  }

  /* ---------- 快捷键 ---------- */
  document.addEventListener('keydown', (e) => {
    // Cmd/Ctrl + K → 聚焦搜索
    if ((e.metaKey || e.ctrlKey) && e.key === 'k') {
      e.preventDefault();
      searchInput?.focus();
    }

    // ESC → 关闭搜索、移动端侧边栏
    if (e.key === 'Escape') {
      if (searchInput && document.activeElement === searchInput) {
        searchInput.value = '';
        searchInput.blur();
      }
      if (window.innerWidth <= 768) {
        document.getElementById('sidebar')?.classList.remove('open');
      }
    }

    // t → 切换主题
    if (e.key === 't' && !e.metaKey && !e.ctrlKey &&
        document.activeElement.tagName !== 'INPUT' &&
        document.activeElement.tagName !== 'TEXTAREA') {
      const current = root.getAttribute('data-theme') || 'dark';
      applyTheme(current === 'dark' ? 'light' : 'dark');
    }
  });

  /* ---------- 进入视口时的淡入动画 ---------- */
  if ('IntersectionObserver' in window) {
    const fadeObserver = new IntersectionObserver(
      (entries) => {
        entries.forEach((entry) => {
          if (entry.isIntersecting) {
            entry.target.classList.add('in-view');
            fadeObserver.unobserve(entry.target);
          }
        });
      },
      { threshold: 0.1, rootMargin: '0px 0px -50px 0px' }
    );

    document.querySelectorAll('.section, .info-card, .code-card, .api-item').forEach((el) => {
      el.classList.add('fade-target');
      fadeObserver.observe(el);
    });
  }

  /* ---------- 控制台彩蛋 ---------- */
  if (window.console && console.log) {
    const style1 = 'color: #ce422b; font-weight: bold; font-size: 18px;';
    const style2 = 'color: #4584b6; font-weight: 500; font-size: 13px;';
    console.log('%crsplotlib %c· Rust + Python 高性能数据可视化', style1, style2);
    console.log('%c版本 v0.1.5 · 2026-06-17', 'color: #6b7785; font-size: 11px;');
  }
})();

// 为淡入动画添加 CSS（动态注入）
(function () {
  const style = document.createElement('style');
  style.textContent = `
    .fade-target {
      opacity: 0;
      transform: translateY(8px);
      transition: opacity 0.5s ease, transform 0.5s ease;
    }
    .fade-target.in-view {
      opacity: 1;
      transform: translateY(0);
    }
    .search-flash {
      animation: flash 1.5s ease;
    }
    @keyframes flash {
      0%, 100% { background-color: transparent; }
      30% { background-color: rgba(206, 66, 43, 0.15); }
    }
    .toc-link.flash {
      color: var(--brand-rust-soft);
      font-weight: 600;
    }
  `;
  document.head.appendChild(style);
})();
