/* Browser controls and plots for OPALX Live. */
window.opalxCharts = {
  install(app) {
    // Preserve colour and slider edits across Live frames until the applied setting changes.
    app.directive("applied-value", (input, { value, oldValue }) => {
      if (value !== oldValue) input.value = value;
    });
    app.component("opalx-splitter", {
      template: `<div class="op-splitter" role="separator" tabindex="0" aria-orientation="vertical"
        aria-label="Right drawer width" aria-controls="op-right" :aria-valuenow="width"
        :aria-valuemin="0" :aria-valuemax="100" :aria-valuetext="width + '% of workspace'"
        @pointerdown="start" @pointermove="drag" @keydown="key"></div>`,
      data() { return { width: 0, grabOffset: 0 }; },
      mounted() {
        const drawer = this.$el.parentElement;
        this.observer = new ResizeObserver(() => {
          this.width = Math.round(100 * drawer.offsetWidth / drawer.parentElement.clientWidth);
        });
        this.observer.observe(drawer);
        this.observer.observe(drawer.parentElement);
      },
      beforeUnmount() { this.observer.disconnect(); },
      methods: {
        start(event) {
          if (event.button !== 0) return;
          this.grabOffset = event.clientX - this.$el.parentElement.getBoundingClientRect().left;
          this.$el.focus();
          this.$el.setPointerCapture(event.pointerId);
        },
        drag(event) {
          if (!this.$el.hasPointerCapture(event.pointerId)) return;
          const drawer = this.$el.parentElement;
          drawer.style.width = (drawer.getBoundingClientRect().right - event.clientX + this.grabOffset) + "px";
        },
        key(event) {
          if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
          event.preventDefault();
          const drawer = this.$el.parentElement;
          const sizes = { ArrowLeft: drawer.offsetWidth + 32, ArrowRight: drawer.offsetWidth - 32,
                          Home: 0, End: drawer.parentElement.clientWidth };
          drawer.style.width = sizes[event.key] + "px";
        }
      }
    });
    app.component("opalx-chart", {
      inject: ["trame"],
      props: ["bunch", "axis", "observable", "start", "stop", "xlabel", "ylabel"],
      template: '<canvas ref="plot" role="img" :aria-label="ylabel + \' versus \' + xlabel" style="width:100%;height:200px"></canvas>',
      mounted() {
        this.samples = [];
        this.offset = this.start;
        this.active = true;
        this.observer = new ResizeObserver(() => this.draw());
        this.observer.observe(this.$refs.plot);
        this.sync();
      },
      beforeUnmount() { this.active = false; this.observer.disconnect(); },
      watch: { start: "sync", stop: "sync", xlabel: "draw", ylabel: "draw" },
      methods: {
        async sync() {
          if (!this.active || this.loading) return;
          this.loading = true;
          this.error = "";
          try {
            // One request at a time per chart. Recheck the window after each reply:
            // tracking or a change to N may already have moved it.
            while (this.active) {
              const end = this.offset + this.samples.length;
              if (this.start < this.offset || this.start > end || this.stop < end) {
                this.samples = [];
              } else if (this.start > this.offset) {
                this.samples.splice(0, this.start - this.offset);
              }
              this.offset = this.start;
              const next = this.offset + this.samples.length;
              if (next >= this.stop) break;
              const page = await this.trame.trigger("diagnostic_samples",
                [this.bunch, this.observable, this.axis, next, this.stop]);
              if (!this.active || !page.length) break;
              this.samples.push(...page);
            }
          } catch (error) {
            this.error = "Could not load diagnostic samples";
          } finally {
            this.loading = false;
            if (this.active) this.draw();
          }
        },
        draw() {
          const canvas = this.$refs.plot;
          if (!canvas || !canvas.clientWidth) return;
          const w = canvas.clientWidth, h = canvas.clientHeight, ratio = window.devicePixelRatio || 1;
          canvas.width = w * ratio; canvas.height = h * ratio;
          const ctx = canvas.getContext("2d");
          ctx.scale(ratio, ratio); ctx.font = "12px system-ui";
          let x0 = Infinity, x1 = -Infinity, y0 = Infinity, y1 = -Infinity, last;
          for (const point of this.samples) {
            const [x, y] = point;
            if (!Number.isFinite(x) || !Number.isFinite(y)) continue;
            x0 = Math.min(x0, x); x1 = Math.max(x1, x);
            y0 = Math.min(y0, y); y1 = Math.max(y1, y);
            last = point;
          }
          ctx.fillStyle = "#234452"; ctx.fillText(this.ylabel, 6, 16, w - 12);
          if (this.error || !last) {
            ctx.fillStyle = "#586c79"; ctx.fillText(this.error || "Waiting for a sample", 8, h / 2, w - 16); return;
          }
          const left = w < 260 ? 48 : 70, right = w - 22, top = 28, bottom = h - 40;
          const xp = x => x1 === x0 ? (left+right)/2 : left+(right-left)*(x-x0)/(x1-x0);
          const yp = y => y1 === y0 ? (top+bottom)/2 : bottom-(bottom-top)*(y-y0)/(y1-y0);
          const ticks = w < 260 ? 2 : 4;
          const tickLabels = (min, max) => {
            const step = (max - min) / ticks;
            const magnitude = Math.max(Math.abs(min), Math.abs(max));
            const digits = step > 0 ? Math.ceil(Math.log10(magnitude / step)) + 1 : 3;
            return value => Number(value.toPrecision(Math.max(3, Math.min(15, digits)))).toString();
          };
          const xLabel = tickLabels(x0, x1), yLabel = tickLabels(y0, y1);
          for (let i=0; i<=ticks; ++i) {
            const f=i/ticks, y=bottom-(bottom-top)*f, x=left+(right-left)*f;
            ctx.strokeStyle="#dce5e9"; ctx.beginPath(); ctx.moveTo(left,y); ctx.lineTo(right,y); ctx.stroke();
            ctx.fillStyle="#415765"; ctx.textAlign="right";
            if (y1 !== y0 || i === ticks/2) ctx.fillText(yLabel(y0+(y1-y0)*f),left-4,y+4,left-6);
            ctx.textAlign="center";
            if (x1 !== x0 || i === ticks/2) ctx.fillText(xLabel(x0+(x1-x0)*f),x,bottom+16,Math.max(30,(right-left)/ticks));
          }
          ctx.textAlign="center"; ctx.fillText(this.xlabel,(left+right)/2,h-5);
          ctx.strokeStyle="#0a766e"; ctx.lineWidth=2; ctx.beginPath();
          let line = false;
          for (const [x,y] of this.samples) {
            if (!Number.isFinite(x) || !Number.isFinite(y)) { line = false; continue; }
            if (line) ctx.lineTo(xp(x),yp(y)); else ctx.moveTo(xp(x),yp(y));
            line = true;
          }
          ctx.stroke();
          ctx.fillStyle="#0a766e"; ctx.beginPath();
          ctx.arc(xp(last[0]),yp(last[1]),3,0,2*Math.PI); ctx.fill();
        }
      }
    });
  }
};
