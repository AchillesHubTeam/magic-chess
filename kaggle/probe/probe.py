import os
def walk(root, depth=0, maxdepth=3):
    print("ROOT", root, "exists", os.path.isdir(root), flush=True)
    if not os.path.isdir(root):
        return
    for entry in sorted(os.listdir(root)):
        path = os.path.join(root, entry)
        print("  " * depth + ("D " if os.path.isdir(path) else "F ") + entry, flush=True)
        if os.path.isdir(path) and depth < maxdepth:
            walk(path, depth + 1, maxdepth)
walk("/kaggle")
walk("/kaggle/input")