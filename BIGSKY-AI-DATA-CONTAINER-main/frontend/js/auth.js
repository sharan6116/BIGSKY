/**
 * Login and Signup form logic for BIGSKY AI DATA CONTAINER.
 */
document.addEventListener("DOMContentLoaded", async () => {
  const api = window.BigSkyAPI;
  const alertEl = document.getElementById("authAlert");

  function showAlert(message, type = "error") {
    if (!alertEl) return;
    alertEl.textContent = message;
    alertEl.className = `alert show ${type === "success" ? "alert-success" : "alert-error"}`;
  }

  function clearAlert() {
    if (!alertEl) return;
    alertEl.className = "alert";
    alertEl.textContent = "";
  }

  // Redirect to dashboard if an active valid session exists
  if (api.getToken()) {
    try {
      await api.request("/auth/me", { skipAuthRedirect: true });
      window.location.href = "dashboard.html";
      return;
    } catch {
      api.clearSession();
    }
  }

  // Toggle password visibility
  document.querySelectorAll(".password-toggle").forEach((btn) => {
    btn.addEventListener("click", () => {
      const target = document.getElementById(btn.dataset.target);
      if (target) {
        target.type = target.type === "password" ? "text" : "password";
      }
    });
  });

  // Login Handler
  const loginForm = document.getElementById("loginForm");
  if (loginForm) {
    loginForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      clearAlert();

      const identifier = document.getElementById("loginIdentifier").value.trim();
      const password = document.getElementById("loginPassword").value;
      const submitBtn = document.getElementById("loginSubmitBtn");

      if (!identifier || !password) {
        showAlert("Please enter your email/username and password.");
        return;
      }

      submitBtn.disabled = true;
      submitBtn.innerHTML = '<span class="spinner"></span> Signing in...';

      try {
        const result = await api.request("/auth/login", {
          method: "POST",
          skipAuthRedirect: true,
          body: JSON.stringify({ identifier, password }),
        });
        api.setSession(result.access_token, result.user);
        showAlert("Login successful! Redirecting to dashboard...", "success");
        setTimeout(() => {
          window.location.href = "dashboard.html";
        }, 450);
      } catch (err) {
        showAlert(err.message || "Unable to sign in. Please check your credentials.");
        submitBtn.disabled = false;
        submitBtn.textContent = "Sign In";
      }
    });
  }

  // Signup Handler
  const signupForm = document.getElementById("signupForm");
  if (signupForm) {
    const passwordInput = document.getElementById("signupPassword");
    const strengthEl = document.getElementById("passwordStrengthText");

    if (passwordInput && strengthEl) {
      passwordInput.addEventListener("input", () => {
        const val = passwordInput.value;
        if (!val) {
          strengthEl.textContent = "Use at least 8 characters with letters and numbers.";
          strengthEl.style.color = "var(--text-muted)";
          return;
        }
        let score = 0;
        if (val.length >= 8) score++;
        if (/[A-Z]/.test(val) && /[a-z]/.test(val)) score++;
        if (/\d/.test(val)) score++;
        if (/[^A-Za-z0-9]/.test(val)) score++;

        if (score <= 1) {
          strengthEl.textContent = "Weak password — add uppercase, numbers, or symbols.";
          strengthEl.style.color = "#fca5a5";
        } else if (score <= 3) {
          strengthEl.textContent = "Good password strength.";
          strengthEl.style.color = "#fde68a";
        } else {
          strengthEl.textContent = "Strong password.";
          strengthEl.style.color = "#6ee7b7";
        }
      });
    }

    signupForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      clearAlert();

      const username = document.getElementById("signupUsername").value.trim();
      const email = document.getElementById("signupEmail").value.trim();
      const password = document.getElementById("signupPassword").value;
      const confirm_password = document.getElementById("signupConfirmPassword").value;
      const submitBtn = document.getElementById("signupSubmitBtn");

      if (!/^[a-zA-Z0-9_-]{3,32}$/.test(username)) {
        showAlert("Username must be 3-32 characters (letters, numbers, underscores, or hyphens).");
        return;
      }
      if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) {
        showAlert("Please enter a valid email address.");
        return;
      }
      if (password.length < 8) {
        showAlert("Password must be at least 8 characters long.");
        return;
      }
      if (password !== confirm_password) {
        showAlert("Password and confirm password do not match.");
        return;
      }

      submitBtn.disabled = true;
      submitBtn.innerHTML = '<span class="spinner"></span> Creating account...';

      try {
        const result = await api.request("/auth/signup", {
          method: "POST",
          skipAuthRedirect: true,
          body: JSON.stringify({ username, email, password, confirm_password }),
        });
        api.setSession(result.access_token, result.user);
        showAlert("Account created successfully! Redirecting to dashboard...", "success");
        setTimeout(() => {
          window.location.href = "dashboard.html";
        }, 500);
      } catch (err) {
        showAlert(err.message || "Registration failed. Please try again.");
        submitBtn.disabled = false;
        submitBtn.textContent = "Create Account";
      }
    });
  }
});
