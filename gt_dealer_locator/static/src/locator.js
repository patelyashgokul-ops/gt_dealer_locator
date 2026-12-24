import { Interaction } from "@web/public/interaction";
import { registry } from "@web/core/registry";
import { _t } from "@web/core/l10n/translation";

class DealerSearch extends Interaction {
    static selector = ".gt_locator form[action='/dealer-locator']";
    dynamicContent = {
        ".gt_geo": { "t-on-click": this.locate },
        "select[name='country']": { "t-on-change": this.clearRegion },
        _root: { "t-on-submit": this.loading },
    };

    clearRegion() {
        this.el.elements.state.options.length = 1;
    }

    loading() {
        this.el.querySelector(".gt_notice").textContent = _t("Searching for dealers…");
    }

    locate(ev) {
        const button = ev.currentTarget;
        const notice = this.el.querySelector(".gt_notice");
        if (!window.isSecureContext || !navigator.geolocation) {
            notice.textContent = _t("Location is unavailable here. Enter your location manually.");
            return;
        }
        button.disabled = true;
        notice.textContent = _t("Finding your location…");
        navigator.geolocation.getCurrentPosition(({ coords }) => {
            if (!this.el.isConnected) {
                return;
            }
            const { lat, lon, radius, sort } = this.el.elements;
            lat.value = coords.latitude;
            lon.value = coords.longitude;
            if (radius.disabled) {
                radius.value = radius.dataset.default || "";
            }
            radius.disabled = false;
            radius.parentElement.hidden = false;
            sort.value = "nearest";
            button.disabled = false;
            notice.textContent = _t("Location ready for proximity only. Choose an optional radius and search.");
        }, (error) => {
            button.disabled = false;
            notice.textContent = error.code === 1
                ? _t("Location access denied. Enter your location manually.")
                : _t("Could not get your location in time. Retry or enter it manually.");
        }, { timeout: 10000, maximumAge: 0 });
    }
}
registry.category("public.interactions").add("gt_dealer_locator.search", DealerSearch);

