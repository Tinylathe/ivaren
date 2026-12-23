// The key of this Ivaren, from the window's address (after "#"). Without it the server shows nothing.
(() => {
  const given = location.hash.slice(1);
  if (given) {
    sessionStorage.setItem("jarvis-key", given); // kept for a reload
    history.replaceState(null, "", location.pathname + location.search);
  }
  window.jarvisKey = given || sessionStorage.getItem("jarvis-key") || "none";
})();
