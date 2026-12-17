"""Save step-labelled browser renders and encode completed PNG sequences."""
from contextlib import suppress
import csv
import shutil
import subprocess
from paraview import simple as pv
from vtkmodules.vtkFiltersCore import vtkImageAppend
from vtkmodules.vtkImagingCore import vtkImageResize
from vtkmodules.vtkIOImage import vtkPNGWriter

from opalx_viz.trame.gallery import CaptureGallery


class ViewCapture:
    DEFAULT_MAX_FRAMES = 300
    EXTRA_RATES = (5, 15, 24, 30, 60)

    def __init__(self, directory):
        self.directory = directory
        directory.mkdir(exist_ok=True)
        self.manifest = None
        self.sequence = None
        self.encoder = None
        self.frames = 0
        self.last_step = None
        self.interval = 1
        self.max_frames = self.DEFAULT_MAX_FRAMES
        self.gallery = CaptureGallery(directory)
        self.serial = self.gallery.last_serial
        self.preparing_rates = False
        self.notice = ""

    def image(self, view, path, overview=None):
        if overview is None:
            width, height = map(int, view.ViewSize)
        else:
            # Capture the two existing cameras without moving either view into another layout.
            panes = vtkImageAppend()
            panes.SetAppendAxis(0)
            for pane in (view, overview):
                image = pane.CaptureWindow(1)
                if image is None:
                    raise OSError("Could not capture both views")
                panes.AddInputData(image)
            panes.Update()
            width, height, _ = panes.GetOutput().GetDimensions()
        scale = min(1, 1280 / max(width, 1), 960 / max(height, 1))
        size = [max(2, int(n * scale) // 2 * 2) for n in (width, height)]
        if overview is None:
            pv.SaveScreenshot(str(path), view, ImageResolution=size)
        else:
            resize = vtkImageResize()
            resize.SetInputConnection(panes.GetOutputPort())
            resize.SetOutputDimensions(*size, 1)
            writer = vtkPNGWriter()
            writer.SetFileName(str(path))
            writer.SetInputConnection(resize.GetOutputPort())
            writer.Write()
        if not path.is_file() or path.stat().st_size == 0:
            raise OSError(f"No image written to {path.name}")

    def publish(self, path):
        self.gallery.index(path)
        self.gallery.save()

    def snapshot(self, view, step, overview=None):
        self.serial += 1
        name = f"view-{step:08d}-{self.serial}.png"
        path = self.directory / name
        self.image(view, path, overview)
        self.publish(path)
        self.notice = f"Saved step {step}"

    def start(self, interval, max_frames=DEFAULT_MAX_FRAMES):
        """Start a new sequence. None keeps recording until an explicit or session stop."""
        if self.manifest or self.encoder:
            return
        if type(interval) is not int or not 1 <= interval <= 10000:
            raise ValueError("Choose a step interval from 1 to 10000.")
        if max_frames is not None and (type(max_frames) is not int or max_frames < 1):
            raise ValueError("Choose a positive whole number of frames or select Unlimited.")
        self.max_frames = max_frames
        self.serial += 1
        self.sequence = self.directory / f"recording-{self.serial:03d}"
        self.sequence.mkdir()
        self.manifest = (self.sequence / "frames.csv").open("w", newline="")
        self.writer = csv.writer(self.manifest)
        self.writer.writerow(("frame", "step", "bunch", "camera"))
        self.frames, self.last_step, self.interval = 0, None, interval

    def record(self, view, step, bunch, camera, overview=None):
        if not self.manifest or (self.last_step is not None and step < self.last_step + self.interval):
            return
        self.image(view, self.sequence / f"{self.frames:04d}.png", overview)
        self.writer.writerow((self.frames, step, bunch, camera))
        self.manifest.flush()
        self.last_step = step
        self.frames += 1
        if self.max_frames is not None and self.frames >= self.max_frames:
            self.stop()

    def cancel(self, error):
        if self.manifest is not None:
            # Closing can retry a failed flush when the recording disk is full.
            with suppress(OSError):
                self.manifest.close()
            self.manifest = None
        self.notice = f"Recording stopped: {error}"

    def stop(self):
        if not self.manifest:
            return
        try:
            self.manifest.close()
            self.manifest = None
            if not self.frames:
                self.notice = "No frames were recorded."
                return
            self.publish(self.sequence)
        except OSError as error:
            self.cancel(error)
            return
        encoder = shutil.which("ffmpeg")
        if encoder is None:
            self.notice = f"FFmpeg is unavailable. The frames are saved in {self.sequence.name}."
            return
        # Pad resized browser frames to a common even canvas for a WebM movie.
        args = [encoder, "-nostdin", "-loglevel", "error", "-framerate", "10", "-i", "%04d.png",
                "-vf", "scale=960:720:force_original_aspect_ratio=decrease:force_divisible_by=2,pad=960:720:(ow-iw)/2:(oh-ih)/2",
                "-c:v", "libvpx-vp9", "-deadline", "realtime", "-cpu-used", "8", "-b:v", "1M", "-pix_fmt", "yuv420p", "-threads", "1", "encoding.webm"]
        self.launch(args)

    def launch(self, args):
        try:
            with (self.sequence / "encoding.log").open("a") as log:
                # The Live service watches FFmpeg progress while shutting down after tracking.
                command = [args[0], "-progress", "../encoding.progress", *args[1:]]
                self.encoder = subprocess.Popen(command, cwd=self.sequence, stdout=log, stderr=log)
        except OSError as error:
            self.notice = f"Could not start movie encoding: {error}. Frames are in {self.sequence.name}."

    def poll(self):
        if self.encoder is None:
            return False
        status = self.encoder.poll()
        if status is None:
            return False
        self.encoder = None
        try:
            if self.preparing_rates:
                self.preparing_rates = False
                # FFmpeg can leave an incomplete output on failure. Publish this batch only on success.
                if status == 0:
                    for rate in self.EXTRA_RATES:
                        self.finish_movie(f"view-{rate}fps.webm")
                self.publish(self.sequence)
                self.notice = (f"Movie ready · {self.frames} frames" if status == 0 else
                               "The 10 fps movie is ready. Additional rates failed; see encoding.log.")
            elif status != 0:
                self.notice = f"Encoding failed. PNGs and encoding.log are in {self.sequence.name}."
            else:
                self.finish_movie("view.webm")
                self.publish(self.sequence)
                # All files contain the same VP9 packets. Only the WebM timestamps change.
                args = [shutil.which("ffmpeg") or "ffmpeg", "-nostdin", "-loglevel", "error", "-i", "view.webm"]
                for rate in self.EXTRA_RATES:
                    args.extend(["-map", "0:v:0", "-c:v", "copy", "-r", str(rate),
                                 "-bsf:v", f"setts=pts=N:dts=N:duration=1:time_base=1/{rate}",
                                 f"encoding-{rate}fps.webm"])
                self.launch(args)
                self.preparing_rates = self.encoder is not None
        except OSError as error:
            self.notice = f"Could not save the movie: {error}. Frames are in {self.sequence.name}."
        return True

    def finish_movie(self, name):
        path = self.sequence / name.replace("view", "encoding", 1)
        if path.stat().st_size == 0:
            raise OSError(f"FFmpeg produced an empty {name}")
        path.replace(self.sequence / name)
