"""Expose the OPALX controls declared in the deck and discovered on the Live proxy."""
import math
import xml.etree.ElementTree as ET

from paraview import simple as pv


class BrowserSteering:
    def __init__(self, state, session, xml):
        self.state = state
        self.link = None
        self.control_docs = {}
        self.journal = (session / "steering.csv").open() if (session / "steering.csv").exists() else None
        self.controls = {}
        self.confirmations = {}
        if xml:
            pv.LoadPlugin(xml, remote=False)
            proxy = ET.parse(xml).find(".//SourceProxy[@name='SteerableParameters_SCALARS']")
            if proxy is not None:
                for hint in proxy.findall(".//CatalystInitializePropertiesWithMesh/Property"):
                    key = hint.attrib["name"]
                    prop = proxy.find(f"./DoubleVectorProperty[@name='{key}']")
                    if prop is not None:
                        self.controls[key] = prop.get("label", key)
                        self.control_docs[key] = prop.findtext("Documentation", "")
                        confirm = proxy.find(f"./IntVectorProperty[@name='{key}Apply']/BooleanDomain")
                        if confirm is not None:
                            self.confirmations[key] = key + "Apply"

    def subscribe(self, link):
        self.link = link
        controls = self.steering()
        groups = {}
        for key, label in self.controls.items():
            if controls and controls.GetProperty(key):
                # OPALX labels keep the complete deck selector before the arrow, including occurrence indices.
                element, arrow, parameter = label.partition("->")
                if not arrow:
                    element, parameter = "Other controls", label
                groups.setdefault(element, []).append({"key": key, "label": parameter})
        self.state.steering_groups = groups
        if groups:
            element = next(iter(groups))
            self.state.steering_element = element
            self.state.selected = groups[element][0]["key"]

    def read_steering(self):
        if self.journal is None:
            return
        for _ in range(64):
            pos = self.journal.tell()
            line = self.journal.readline()
            if not line.endswith("\n"):
                self.journal.seek(pos)
                break
            status, step, key, value = line.rstrip("\n").split(",")
            if status == "applied" and key in self.controls:
                self.state.tracker_notice = f"Applied {self.controls[key]} = {value} at step {step}"
                self.confirmations.pop(key, None)
                if self.state.selected == key:
                    self.state.needs_confirmation = False
            elif status == "rejected":
                self.state.tracker_notice = f"Tracker rejected the steering batch before step {step}"

    def steering(self):
        manager = self.link.GetInsituProxyManager() if self.link else None
        return manager.GetProxy("sources", "SteeringParameters_SCALARS") if manager else None

    def select(self, selected, **_):
        proxy = self.steering()
        prop = proxy.GetProperty(selected) if proxy and selected in self.controls else None
        self.state.loaded_parameter = selected if prop else ""
        self.state.value = format(prop.GetElement(0), ".15g") if prop else ""
        self.state.members = self.control_docs.get(selected, "")
        self.state.needs_confirmation = selected in self.confirmations
        self.state.confirmed = False
        self.state.notice = ""

    def apply(self, key, value, confirmed):
        if "steering" not in self.state.features:
            return
        proxy = self.steering()
        if key != self.state.selected or key != self.state.loaded_parameter:
            return
        if key not in self.controls or not proxy or not proxy.GetProperty(key):
            return
        try:
            value = float(value)
            if not math.isfinite(value):
                raise ValueError
        except (ValueError, TypeError):
            self.state.notice = "Enter a finite number."
            return
        if key in self.confirmations:
            if confirmed is not True:
                self.state.notice = "Confirm the common setting for all matched elements."
                return
            proxy.GetProperty(self.confirmations[key]).SetElement(0, 1)
        proxy.GetProperty(key).SetElement(0, value)
        proxy.UpdateVTKObjects()
        self.link.GetInsituProxyManager().Modified()
        self.state.confirmed = False
        self.state.notice = f"Submitted {self.controls[key]} = {value:g}"
