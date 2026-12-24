function filterRegions(form) {
    const { country, state } = form.elements;
    for (const option of state.options) {
        if (option.value) {
            option.hidden = option.disabled = option.dataset.country !== country.value;
            if (option.disabled && option.selected) {
                state.value = "";
            }
        }
    }
}

document.querySelectorAll(".gt_enquiry").forEach(filterRegions);
document.addEventListener("change", (event) => {
    if (event.target.matches(".gt_enquiry select[name=country]")) {
        filterRegions(event.target.form);
    }
});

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
        filterRegions(form);
        form.removeAttribute("aria-busy");
        form.querySelector("button").disabled = false;
        form.querySelector("[role=status]").hidden = true;
    }
});
