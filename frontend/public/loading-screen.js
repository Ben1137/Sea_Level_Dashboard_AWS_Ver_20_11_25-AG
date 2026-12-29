// Remove the loading screen once the page has loaded (was an inline script in index.html;
// moved here so the Content-Security-Policy can stay script-src 'self').
window.addEventListener('load', function () {
  setTimeout(function () {
    var loader = document.getElementById('loading-screen');
    if (loader) {
      loader.style.opacity = '0';
      loader.style.transition = 'opacity 0.3s ease';
      setTimeout(function () { loader.remove(); }, 300);
    }
  }, 500);
});
