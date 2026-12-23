// The key of this Ivaren, from the window's address (after "#"). Without it the server shows nothing.
(() => {
  const given = location.hash.slice(1);
  if (given) {
    sessionStorage.setItem("ivaren-key", given); // kept for a reload
    history.replaceState(null, "", location.pathname + location.search);
  }
  window.ivarenKey = given || sessionStorage.getItem("ivaren-key") || "none";
})();
