document.addEventListener("submit", (event) => {
    const form = event.target;
    if (!form.matches(".gt_enquiry")) {
        return;
    }
    if (form.getAttribute("aria-busy") === "true") {
        event.preventDefault();
        return;
    }
    form.setAttribute("aria-busy", "true");
    form.querySelector("button").disabled = true;
    form.querySelector("[role=status]").hidden = false;
});
window.addEventListener("pageshow", () => {
    for (const form of document.querySelectorAll(".gt_enquiry")) {
        form.removeAttribute("aria-busy");
        form.querySelector("button").disabled = false;
        form.querySelector("[role=status]").hidden = true;
    }
});
