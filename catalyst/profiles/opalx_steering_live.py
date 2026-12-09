"""Attach OPALX RF properties to a native ParaView Live listener."""
import os

from paraview import servermanager as sm
from paraview import simple as pv


def on_live_listener(callback):
    manager = sm.ActiveConnection.Session.GetSessionProxyManager()

    def registered(manager, _event):
        for i in range(manager.GetNumberOfProxies("coprocessing")):
            name = manager.GetProxyName("coprocessing", i)
            link = manager.GetProxy("coprocessing", name)
            if link.GetXMLName() == "LiveInsituLink":
                manager.RemoveObserver(observer)
                callback(link)
                return

    observer = manager.AddObserver("RegisterEvent", registered)
    registered(manager, None)
    return observer


def enable_steering(link):
    def connected(link, _event):
        manager = link.GetInsituProxyManager()
        if manager:
            controls = manager.GetProxy("sources", "SteeringParameters_SCALARS")
            if controls:
                # The Live link sends state on Apply when its proxy manager is marked modified.
                controls.AddObserver("PropertyModifiedEvent", lambda *_: manager.Modified())

    link.AddObserver("ConnectionCreatedEvent", connected)
    connected(link, None)


if __name__ == "__main__":
    pv.LoadPlugin(os.environ["OPALX_LIVE_PROXY_XML"], remote=False)
    on_live_listener(enable_steering)
