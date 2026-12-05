"""Desktop controls for pairing, inspecting and revoking thin devices."""
from ipaddress import ip_address
import socket
import tkinter as tk
from tkinter import ttk, messagebox
from urllib.parse import urlencode

from devices import lan_ip
from endpoint_tls import fingerprint


class EndpointPanel(tk.Toplevel):
    @classmethod
    def open_for(cls, app):
        for window in app.root.winfo_children():
            if isinstance(window, cls):
                window.deiconify()
                window.lift()
                window.refresh()
                return window
        return cls(app)

    def __init__(self,app):
        super().__init__(app.root)
        self.app=app;self.store=app.endpoints
        self.title("Paired devices");self.geometry("585x580")
        content=ttk.Frame(self,padding=14);content.pack(fill="both",expand=True)
        self.lan=tk.BooleanVar(value=False)
        self.scope = ttk.Checkbutton(content,text="Allow phones on my private Wi-Fi",variable=self.lan)
        self.scope.pack(anchor="w")
        row=ttk.Frame(content);row.pack(fill="x")
        ttk.Button(row,text="Start secure link",command=self.start).pack(side="left")
        ttk.Button(row,text="Stop link",command=self.stop).pack(side="left",padx=4)
        self.address=tk.StringVar();ttk.Label(content,textvariable=self.address,wraplength=545).pack(anchor="w",pady=4)
        ttk.Button(content,text="Show public certificate",command=self.certificate).pack(anchor="w")
        ttk.Label(content,text="New device name").pack(anchor="w",pady=(9,0))
        self.name=ttk.Entry(content);self.name.pack(fill="x")
        self.name.accessibility_label="New device name"
        row=ttk.Frame(content);row.pack(fill="x",pady=4)
        self.role=ttk.Combobox(row,values=["phone","robot"],state="readonly",width=10);self.role.set("phone");self.role.pack(side="left")
        self.role.accessibility_label="Device role"
        ttk.Button(row,text="Create 5-minute pairing code",command=self.invite).pack(side="left",padx=4)
        self.code=tk.StringVar();self.link="";self.app_link=""
        ttk.Entry(content,textvariable=self.code,state="readonly").pack(fill="x")
        ttk.Button(content,text="Copy pairing link",command=self.copy_link).pack(anchor="w",pady=3)
        ttk.Button(content,text="Copy phone app link",command=self.copy_app_link).pack(anchor="w")
        self.devices=ttk.Treeview(content,columns=("role","mic","camera"),show="tree headings",height=5,selectmode="browse")
        self.devices.heading("#0",text="Device");self.devices.column("#0",width=150)
        for col,heading in (("role","Role"),("mic","Microphone"),("camera","Camera")):
            self.devices.column(col,width=85);self.devices.heading(col,text=heading)
        self.devices.pack(fill="both",expand=True,pady=7)
        row=ttk.Frame(content);row.pack(fill="x")
        ttk.Button(row,text="Refresh",command=self.refresh).pack(side="left")
        ttk.Button(row,text="Revoke selected device…",command=self.revoke).pack(side="left",padx=4)
        ttk.Button(row,text="Try virtual HTTPS robot",command=self.robot).pack(side="left")
        self.status=tk.StringVar();ttk.Label(content,textvariable=self.status,wraplength=545).pack(anchor="w",pady=7)
        self.refresh()

    def start(self):
        if self.app.endpoint_service:return
        try:
            host=lan_ip() if self.lan.get() else "127.0.0.1"
            self.app.start_endpoint(host, 47633)
        except (ValueError,OSError,RuntimeError,ImportError) as err:
            self.status.set(str(err));return
        self.refresh()

    def stop(self):
        self.app.stop_endpoint()
        self.code.set("");self.link="";self.app_link="";self.refresh()

    def refresh(self):
        pair=self.app.endpoint_service
        if pair:
            server,cert=pair
            host=server.server_address[0]
            self.lan.set(not ip_address(host).is_loopback)
            self.scope.state(["disabled"])
            self.address.set(f"https://{host}:{server.server_port}/\nCertificate SHA-256: {fingerprint(cert)}\nStop the link to change Wi-Fi access.")
        else:
            self.scope.state(["!disabled"])
            self.address.set("Secure link is off.")
        for child in self.devices.get_children():self.devices.delete(child)
        for row in self.store.devices():
            robot=row["role"]=="robot"
            self.devices.insert("","end",iid=row["id"],text=row["label"],values=(row["role"],
                                ("Muted" if row["muted"] else "Enabled") if robot else "—",
                                ("Open" if row["camera"] else "Closed") if robot else "—"))

    def certificate(self):
        if self.app.endpoint_service:
            from tkinter import filedialog
            from pathlib import Path
            out=filedialog.asksaveasfilename(parent=self,title="Save public certificate",initialfile="Pip-certificate.pem",defaultextension=".pem")
            if out:Path(out).write_bytes(self.app.endpoint_service[1].read_bytes())

    def invite(self):
        if not self.app.endpoint_service:return self.status.set("Start the secure link first.")
        try:code=self.store.invite(self.name.get(),self.role.get())
        except ValueError as err:return self.status.set(str(err))
        server,cert=self.app.endpoint_service;host,port=server.server_address
        self.code.set(code);self.link=f"https://{host}:{port}/#"+urlencode({"code":code})
        # The iPhone and Android apps pair from this link and trust only this certificate.
        self.app_link=("pip://pair?"+urlencode({"u":f"https://{host}:{port}","c":code,"f":fingerprint(cert),
                                               "n":socket.gethostname()})) if self.role.get()=="phone" else ""
        self.status.set("This code works once and expires in five minutes.")

    def copy_link(self):
        if self.link:self.app.copy(self.link);self.status.set("Pairing link copied.")

    def copy_app_link(self):
        if self.app_link:self.app.copy(self.app_link);self.status.set("Phone app link copied. Open it on the phone to pair.")

    def revoke(self):
        ids=self.devices.selection()
        if ids and messagebox.askyesno("Revoke device?", "Stop this device from accessing Pip?",parent=self,default="no"):
            self.store.revoke(ids[0]);self.refresh()

    def robot(self):
        if not self.app.endpoint_service:self.start()
        if self.app.endpoint_service:
            from endpoint_robot import DeviceClient, VirtualRobot
            from phone_inbox import protect
            server,cert=self.app.endpoint_service;host,port=server.server_address
            existing=next((w for w in self.winfo_children() if isinstance(w,VirtualRobot)),None)
            if existing:
                existing.lift();return
            try:
                keyfile=self.app.j.home/"virtual-robot.dpapi"
                token=protect(keyfile.read_text(),decrypt=True) if keyfile.exists() else ""
                client=DeviceClient(f"https://{host}:{port}",cert,token)
                if not self.store.authenticate(token):
                    client.pair(self.store.invite("Virtual Sprout","robot"))
                    keyfile.write_text(protect(client.token),encoding="ascii")
                client.request("sensors",{"muted":True,"camera":False})
                VirtualRobot(self,client)
            except (ValueError,OSError,RuntimeError) as error:self.status.set(str(error))
