/**
 * Landing page interactivity for BIGSKY AI DATA CONTAINER.
 */
document.addEventListener("DOMContentLoaded", () => {
  const mobileBtn = document.getElementById("mobileMenuBtn");
  const navDrawer = document.getElementById("navDrawer");

  if (mobileBtn && navDrawer) {
    mobileBtn.addEventListener("click", () => {
      navDrawer.classList.toggle("open");
    });

    navDrawer.querySelectorAll("a").forEach((link) => {
      link.addEventListener("click", () => navDrawer.classList.remove("open"));
    });
  }

  // Update primary CTA if user already holds a session token
  const getStartedBtn = document.getElementById("heroGetStartedBtn");
  if (getStartedBtn && window.BigSkyAPI && window.BigSkyAPI.getToken()) {
    getStartedBtn.href = "dashboard.html";
    getStartedBtn.textContent = "Open Dashboard";
  }
});
