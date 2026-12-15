/* Orthographic laboratory map. The cached lattice and the live marker share a metre scale. */
window.opalxTopView = {
  install(app) {
    app.component("opalx-top-view", {
      props: ["lattice", "position", "bunch", "notice"],
      template: `<div class="op-map-body">
        <div v-if="lattice" ref="plot" class="op-map-plot">
          <svg :viewBox="'0 0 '+width+' '+height" role="img" aria-label="Laboratory top view of the beamline">
            <image :href="lattice.image" :x="zpx(lattice.bounds[0])" :y="xpx(lattice.bounds[3])"
              :width="(lattice.bounds[1]-lattice.bounds[0])*scale" :height="(lattice.bounds[3]-lattice.bounds[2])*scale"
              preserveAspectRatio="none" />
            <path :d="'M40 12V'+(height-32)+'H'+(width-12)" fill="none" stroke="#80919a"/>
            <g v-for="v in zticks" :key="'z'+v" :transform="'translate('+zpx(v)+','+(height-32)+')'">
              <path d="M0 0v4" stroke="#80919a"/><text y="15" text-anchor="middle">{{label(v)}}</text>
            </g>
            <g v-for="v in xticks" :key="'x'+v" :transform="'translate(40,'+xpx(v)+')'">
              <path d="M0 0h-4" stroke="#80919a"/><text x="-6" dy=".32em" text-anchor="end">{{label(v)}}</text>
            </g>
            <text :x="(width+28)/2" :y="height-2" text-anchor="middle">Lab z (m)</text>
            <text transform="translate(10 12) rotate(-90)" text-anchor="end">Lab x (m)</text>
            <g v-if="position" class="op-frame-marker" :transform="'translate('+zpx(position[0])+','+xpx(position[1])+')'">
              <title>Bunch {{bunch}} frame origin</title>
              <circle r="6.5" fill="white" stroke="#142c43" stroke-width="1.5"/><circle r="4" fill="#1169c2"/>
            </g>
          </svg>
        </div>
        <p v-else class="op-map-notice">{{notice}}</p>
        <ul v-if="lattice" class="op-map-legend" aria-label="Beamline element colours">
          <li v-for="(colour, type) in lattice.legend" :key="type">
            <i aria-hidden="true" :style="{backgroundColor: colour}"></i>{{type || 'Unspecified type'}}
          </li>
        </ul>
        <div class="op-map-caption">
          <span v-if="position"><i aria-hidden="true"></i>Bunch {{bunch}} frame · z {{coordinate(position[0])}} m · x {{coordinate(position[1])}} m</span>
          <span v-else>Waiting for the bunch frame…</span>
        </div>
      </div>`,
      data() { return { width: 400, height: 220 }; },
      mounted() {
        this.observer = new ResizeObserver(([entry]) => {
          this.width = Math.max(100, entry.contentRect.width);
          this.height = Math.max(80, entry.contentRect.height);
        });
        if (this.$refs.plot) this.observer.observe(this.$refs.plot);
      },
      updated() { if (this.$refs.plot) this.observer.observe(this.$refs.plot); },
      beforeUnmount() { this.observer.disconnect(); },
      computed: {
        extent() {
          let [zl, zh, xl, xh] = this.lattice.bounds;
          if (this.position) {
            zl = Math.min(zl, this.position[0]); zh = Math.max(zh, this.position[0]);
            xl = Math.min(xl, this.position[1]); xh = Math.max(xh, this.position[1]);
          }
          return [zl, zh, xl, xh];
        },
        scale() {
          const [zl, zh, xl, xh] = this.extent;
          return Math.min((this.width-72)/(zh-zl), (this.height-64)/(xh-xl));
        },
        zticks() { return this.ticks(this.extent[0], this.extent[1], (this.extent[1]-this.extent[0])*this.scale/65); },
        xticks() { return this.ticks(this.extent[2], this.extent[3], (this.extent[3]-this.extent[2])*this.scale/40); }
      },
      methods: {
        zpx(v) { return (this.width+28)/2+(v-(this.extent[0]+this.extent[1])/2)*this.scale; },
        xpx(v) { return (this.height-20)/2-(v-(this.extent[2]+this.extent[3])/2)*this.scale; },
        ticks(lo, hi, count) {
          if ((hi-lo)*this.scale < 34) return [(lo+hi)/2];
          const raw = (hi-lo)/Math.max(1, count);
          const base = 10**Math.floor(Math.log10(raw));
          const step = base*[1,2,5,10].find(n => n*base >= raw);
          const values = [];
          const first = Math.ceil(lo/step);
          const n = Math.floor(hi/step) - first + 1;
          for (let i=0; i<n; ++i) values.push((first+i)*step);
          return values;
        },
        label(v) { return Number(v.toPrecision(4)).toString(); },
        coordinate(v) { return Number(v.toPrecision(5)).toString(); }
      }
    });
  }
};
