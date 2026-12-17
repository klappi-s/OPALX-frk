// Register independently of the charts. The browser can load the scripts in either order.
window.opalxJpeg = { install(app) {
  app.component('opalx-pane', {
    props: ['image'],
    emits: ['interact'],
    template: `<div style="width:100%; height:100%; touch-action:none; cursor:grab"
      @contextmenu.prevent @pointerdown="start" @pointermove="drag"
      @pointerup="stop" @pointercancel="stop" @wheel.prevent="zoom">
      <img v-if="image" :src="image" draggable="false" alt="OPALX Live"
           style="width:100%; height:100%; object-fit:contain; pointer-events:none" />
    </div>`,
    mounted() {
      this.observer = new ResizeObserver(() => {
        clearTimeout(this.sizeTimer);
        this.sizeTimer = setTimeout(() => this.$emit('interact',
          ['size', this.$el.clientWidth, this.$el.clientHeight]), 80);
      });
      this.observer.observe(this.$el);
    },
    beforeUnmount() {
      this.observer.disconnect();
      clearTimeout(this.sizeTimer);
      clearTimeout(this.dragTimer);
      this.$emit('interact', ['size', 0, 0]);
    },
    methods: {
      start(e) {
        this.$el.setPointerCapture(e.pointerId);
        this.mode = e.shiftKey || e.button === 1 ? 'pan' : e.button === 2 ? 'zoom' : 'rotate';
        this.x = e.clientX;
        this.y = e.clientY;
      },
      drag(e) {
        if (!this.mode) return;
        this.toX = e.clientX;
        this.toY = e.clientY;
        if (!this.dragTimer) this.dragTimer = setTimeout(() => this.flush(), 50);
      },
      flush() {
        clearTimeout(this.dragTimer);
        this.dragTimer = null;
        this.$emit('interact', [this.mode, (this.toX - this.x) / this.$el.clientWidth,
          (this.toY - this.y) / this.$el.clientHeight]);
        this.x = this.toX;
        this.y = this.toY;
      },
      stop() {
        if (this.dragTimer) this.flush();
        this.mode = null;
      },
      zoom(e) {
        this.$emit('interact', ['zoom', 0, Math.sign(e.deltaY) * 0.14]);
      },
    },
  });
}};
