#!/usr/bin/env python3
"""Fleet technician workstation dialog for delivery of signed host updates."""
import json
from pathlib import Path
import queue
import tempfile
import threading

from deploy_host_update import assignment, copy_package, deliver


def inspect(paths):
    with paths['assignment'].open('rb') as stream:
        raw = stream.read(16385)
    if len(raw) > 16384:
        raise ValueError('Assignment too large')
    device = assignment(json.loads(raw))
    with tempfile.TemporaryDirectory(prefix='jobbi-review-') as tmp:
        manifest = copy_package(paths['package'], Path(tmp), paths['public'])
    return device, manifest


def main():
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk

    root = tk.Tk()
    root.title('JobbiSoft Fleet · Signed host update')
    panel = ttk.Frame(root, padding=16)
    panel.grid(sticky='nsew')
    panel.columnconfigure(1, weight=1)
    choices = {
        'assignment': 'Verified Fleet relay assignment',
        'identity': 'Technician SSH private key',
        'public': 'Pinned release signing public key',
        'package': 'Signed package folder',
    }
    values = {key: tk.StringVar() for key in choices}
    for row, (key, label) in enumerate(choices.items()):
        ttk.Label(panel, text=label).grid(row=row, column=0, sticky='w', padx=(0, 8), pady=4)
        ttk.Entry(panel, textvariable=values[key], width=48).grid(row=row, column=1, sticky='ew')
        def browse(field=key):
            choose = filedialog.askdirectory if field == 'package' else filedialog.askopenfilename
            selected = choose(parent=root)
            if selected:
                values[field].set(selected)
        ttk.Button(panel, text='Browse', command=browse).grid(row=row, column=2, padx=(8, 0))
    message = tk.StringVar(value='Select the appliance assignment and signed package.')
    ttk.Label(panel, textvariable=message, wraplength=550).grid(row=5, column=0, columnspan=3, sticky='w')
    results = queue.Queue()

    def work(operation, on_result, failure):
        review.state(['disabled'])
        def worker():
            try:
                results.put((True, operation()))
            except Exception:
                results.put((False, None))
        def poll():
            try:
                success, result = results.get_nowait()
            except queue.Empty:
                root.after(120, poll)
                return
            if success == 'progress':
                message.set(result)
                root.after(120, poll)
                return
            review.state(['!disabled'])
            if success:
                on_result(result)
            else:
                message.set(failure)
        threading.Thread(target=worker, daemon=True).start()
        root.after(120, poll)

    def review_release():
        if not all(entry.get() for entry in values.values()):
            message.set('Select all four inputs.')
            return
        paths = {key: Path(entry.get()).absolute() for key, entry in values.items()}
        message.set('Verifying package signature and bundle digest…')
        def confirm(result):
            device, manifest = result
            details = (f"Appliance {device['agent']}\nRelay {device['relay']}\n"
                       f"Current revision {manifest['base']}\nSigned target {manifest['target']}\n"
                       f"Sequence {manifest['sequence']}\n\n"
                       "Confirm this customer authorized standing maintenance. Stage this update?")
            message.set('Package signature verified.')
            if not messagebox.askyesno('Confirm staging', details, parent=root):
                return
            message.set('Connecting and staging the signed package…')
            work(lambda: deliver(device, paths['identity'], paths['public'], paths['package'],
                                 expected=manifest, progress=lambda line: results.put(('progress',line))),
                 lambda _: message.set('Signed package staged. Restart and verify from Owner Tools.'),
                 'Delivery could not be confirmed. Check the appliance update status before retrying.')
        work(lambda: inspect(paths), confirm, 'Package verification failed. Check the assignment, package and trusted public key.')

    review = ttk.Button(panel, text='Review signed update', command=review_release)
    review.grid(row=4, column=0, columnspan=3, sticky='w', pady=10)
    root.mainloop()


if __name__ == '__main__':
    main()
