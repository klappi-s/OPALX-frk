/* The Live drawer and the saved HTML page use the same capture picker and media controls. */
class OpalxCaptureHistory extends HTMLElement {
  static get observedAttributes() { return ["entries"]; }

  constructor() {
    super();
    const root = this.attachShadow({mode: "open"});
    root.innerHTML = `<style>
      :host {display:block;color:inherit;font:inherit}
      [hidden] {display:none!important}
      label {display:block;margin:.65rem 0 .25rem;font-weight:600}
      select {max-width:100%;width:100%;font:inherit;padding:.3rem;color:inherit}
      #items option {padding:.2rem .35rem}
      #rates select {width:auto;margin-left:.5rem}
      img,video {display:block;width:100%;max-height:65vh;object-fit:contain;background:#101922;margin:.65rem 0}
      a {display:inline-block;color:#086d68;margin:.35rem 0}
      p {margin:.4rem 0}
    </style>
    <p id="empty">No captures yet.</p><section hidden>
      <label for="items">Capture history</label><select id="items"></select>
      <img hidden alt=""><video hidden controls playsinline preload="metadata"></video>
      <label id="rates" hidden>Playback FPS <select aria-label="Playback FPS"></select></label>
      <a hidden download></a><p id="pending" hidden>Preview of the first recorded frame.</p>
    </section>`;
    this.picker = root.querySelector("#items");
    this.rates = root.querySelector("#rates select");
    this.video = root.querySelector("video");
    this.picture = root.querySelector("img");
    this.link = root.querySelector("a");
    this.items = [];
    this.picker.onchange = () => this.show();
    this.rates.onchange = () => this.showMovie();
  }
  connectedCallback() { this.update(); }
  attributeChangedCallback() { if (this.isConnected) this.update(); }

  update() {
    const previous = this.items;
    this.items = JSON.parse(this.getAttribute("entries") || "[]");
    const old = this.picker.value;
    const latest = this.items[0]?.id;
    this.shadowRoot.querySelector("#empty").hidden = !!latest;
    this.shadowRoot.querySelector("section").hidden = !latest;
    this.picker.size = Math.max(2, Math.min(5, this.items.length));
    this.picker.replaceChildren(...this.items.map(item => new Option(item.label, item.id)));
    if (!latest) return;
    // Keep an older capture open; follow new captures while looking at the most recent one.
    const keepSelection = old !== previous[0]?.id || !this.video.paused;
    this.picker.value = keepSelection && this.items.some(item => item.id === old) ? old : latest;
    this.show();
  }
  asset(path) { return (this.getAttribute("base") || "") + path; }
  show() {
    const item = this.items.find(item => item.id === this.picker.value);
    if (!item) return;
    const rates = Object.keys(item.movies || {}).sort((a, b) => Number(a) - Number(b));
    const fps = this.rates.value;
    this.rates.replaceChildren(...rates.map(rate => new Option(rate, rate)));
    const isMovie = rates.length > 0;
    this.shadowRoot.querySelector("#rates").hidden = !isMovie;
    this.shadowRoot.querySelector("#pending").hidden = item.movies === null || isMovie;
    this.video.hidden = !isMovie;
    this.picture.hidden = isMovie;
    if (isMovie) {
      this.rates.value = rates.includes(fps) ? fps : rates.includes("10") ? "10" : rates[0];
      this.video.poster = this.asset(item.preview);
      this.showMovie();
    } else {
      if (this.video.hasAttribute("src")) {
        this.video.pause(); this.video.removeAttribute("src"); this.video.load();
      }
      this.picture.src = this.asset(item.preview);
      this.picture.alt = item.label;
      this.link.hidden = item.movies !== null;
      this.link.href = this.picture.src;
      this.link.download = item.preview;
      this.link.textContent = "Download PNG";
    }
  }
  showMovie() {
    const item = this.items.find(item => item.id === this.picker.value);
    const fps = this.rates.value;
    const url = this.asset(item.movies[fps]);
    if (this.video.getAttribute("src") !== url) this.video.src = url;
    this.link.hidden = false;
    this.link.href = url;
    this.link.download = item.id + "-" + fps + "fps.webm";
    this.link.textContent = "Download movie";
  }
}
customElements.define("opalx-capture-history", OpalxCaptureHistory);
