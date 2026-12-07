const form = document.getElementById("authForm");
const toggle = form.querySelector(".password-toggle");
const passwords = [...form.querySelectorAll('input[type="password"]')];
const [password, confirmation] = passwords;

toggle.hidden = false;
toggle.addEventListener("click", () => {
  const visible = password.type === "password";
  passwords.forEach((field) => { field.type = visible ? "text" : "password"; });
  toggle.querySelector("[data-eye-open]").toggleAttribute("hidden", visible);
  toggle.querySelector("[data-eye-closed]").toggleAttribute("hidden", !visible);
  toggle.title = visible ? "Hide password" : "Show password";
  toggle.setAttribute("aria-label", toggle.title);
});

if (confirmation) {
  const checkConfirmation = () => confirmation.setCustomValidity(
    confirmation.value && confirmation.value !== password.value ? "The passwords do not match." : "",
  );
  password.addEventListener("input", checkConfirmation);
  confirmation.addEventListener("input", checkConfirmation);
}
