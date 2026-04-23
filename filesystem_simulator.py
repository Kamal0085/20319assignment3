import argparse


class FileSystemSimulator:
    def __init__(self, method, total_blocks):
        self.method = method.lower()
        self.total_blocks = total_blocks
        self.free_blocks = [True] * total_blocks

        # root directory
        self.fs = {
            "type": "dir",
            "children": {}
        }

        self.next_inode = 1
        self.open_files = set()
        self.journal = []

        # for FAT
        self.fat = [-2] * total_blocks  # -2 means free, -1 means end

        # for inode
        self.inode_cache = set()   # only open files loaded in memory
        self.direct_limit = 4
        self.indirect_limit = 8

    # -----------------------------
    # path helpers
    # -----------------------------
    def split_path(self, path):
        return [x for x in path.strip("/").split("/") if x]

    def get_parent_dir(self, path):
        parts = self.split_path(path)
        if len(parts) == 0:
            return None, None

        name = parts[-1]
        current = self.fs

        for p in parts[:-1]:
            if p not in current["children"]:
                return None, None
            current = current["children"][p]

            if current["type"] == "softlink":
                target = self.resolve_path(current["target"])
                if target is None:
                    return None, None
                current = target

            if current["type"] != "dir":
                return None, None

        return current, name

    def resolve_path(self, path):
        if path == "/":
            return self.fs

        parts = self.split_path(path)
        current = self.fs

        for p in parts:
            if current["type"] != "dir":
                return None
            if p not in current["children"]:
                return None

            current = current["children"][p]

            if current["type"] == "softlink":
                current = self.resolve_path(current["target"])
                if current is None:
                    return None

        return current

    # -----------------------------
    # journal
    # -----------------------------
    def log(self, msg):
        self.journal.append(msg)

    # -----------------------------
    # directory
    # -----------------------------
    def mkdir(self, path):
        parent, name = self.get_parent_dir(path)
        if parent is None:
            print("MKDIR failed:", path)
            return
        if name in parent["children"]:
            print("MKDIR failed: already exists")
            return

        self.log("BEGIN MKDIR " + path)
        parent["children"][name] = {
            "type": "dir",
            "children": {}
        }
        self.log("COMMIT MKDIR " + path)

    # -----------------------------
    # allocation helpers
    # -----------------------------
    def contiguous_allocate(self, size):
        if size == 0:
            return {"start": None, "length": 0}

        count = 0
        start = -1

        for i in range(self.total_blocks):
            if self.free_blocks[i]:
                if count == 0:
                    start = i
                count += 1
                if count == size:
                    for j in range(start, start + size):
                        self.free_blocks[j] = False
                    return {"start": start, "length": size}
            else:
                count = 0
                start = -1

        return None

    def contiguous_free(self, meta):
        if meta["start"] is None:
            return
        for i in range(meta["start"], meta["start"] + meta["length"]):
            self.free_blocks[i] = True

    def contiguous_blocks(self, meta):
        if meta["start"] is None:
            return []
        return list(range(meta["start"], meta["start"] + meta["length"]))

    def fat_allocate(self, size):
        if size == 0:
            return {"first": None, "length": 0}

        blocks = []
        for i in range(self.total_blocks):
            if self.free_blocks[i]:
                blocks.append(i)
                if len(blocks) == size:
                    break

        if len(blocks) < size:
            return None

        for b in blocks:
            self.free_blocks[b] = False

        for i in range(len(blocks) - 1):
            self.fat[blocks[i]] = blocks[i + 1]
        self.fat[blocks[-1]] = -1

        return {"first": blocks[0], "length": size}

    def fat_free(self, meta):
        if meta["first"] is None:
            return

        cur = meta["first"]
        while cur != -1:
            nxt = self.fat[cur]
            self.free_blocks[cur] = True
            self.fat[cur] = -2
            cur = nxt

    def fat_blocks(self, meta):
        result = []
        if meta["first"] is None:
            return result

        cur = meta["first"]
        while cur != -1:
            result.append(cur)
            cur = self.fat[cur]
        return result

    def inode_allocate(self, size):
        if size == 0:
            return {"direct": [], "indirect_block": None, "indirect": []}

        if size > self.direct_limit + self.indirect_limit:
            return None

        blocks = []
        needed = size

        # data blocks first
        for i in range(self.total_blocks):
            if self.free_blocks[i]:
                blocks.append(i)
                if len(blocks) == needed:
                    break

        if len(blocks) < needed:
            return None

        direct_count = min(size, self.direct_limit)
        indirect_count = max(0, size - direct_count)

        direct = blocks[:direct_count]
        indirect = blocks[direct_count:]

        indirect_block = None

        # if indirect exists, need one extra block for pointer block
        if indirect_count > 0:
            found = None
            used_set = set(blocks)
            for i in range(self.total_blocks):
                if self.free_blocks[i] and i not in used_set:
                    found = i
                    break
            if found is None:
                return None
            indirect_block = found
            self.free_blocks[indirect_block] = False

        for b in blocks:
            self.free_blocks[b] = False

        return {
            "direct": direct,
            "indirect_block": indirect_block,
            "indirect": indirect
        }

    def inode_free(self, meta):
        for b in meta["direct"]:
            self.free_blocks[b] = True
        for b in meta["indirect"]:
            self.free_blocks[b] = True
        if meta["indirect_block"] is not None:
            self.free_blocks[meta["indirect_block"]] = True

    def inode_blocks(self, meta):
        return meta["direct"] + meta["indirect"]

    def allocate(self, size):
        if self.method == "contiguous":
            return self.contiguous_allocate(size)
        elif self.method == "fat":
            return self.fat_allocate(size)
        elif self.method == "inode":
            return self.inode_allocate(size)
        return None

    def free_alloc(self, meta):
        if self.method == "contiguous":
            self.contiguous_free(meta)
        elif self.method == "fat":
            self.fat_free(meta)
        elif self.method == "inode":
            self.inode_free(meta)

    def get_blocks(self, meta):
        if self.method == "contiguous":
            return self.contiguous_blocks(meta)
        elif self.method == "fat":
            return self.fat_blocks(meta)
        elif self.method == "inode":
            return self.inode_blocks(meta)
        return []

    # -----------------------------
    # file operations
    # -----------------------------
    def create(self, path, size):
        parent, name = self.get_parent_dir(path)
        if parent is None:
            print("CREATE failed:", path)
            return
        if name in parent["children"]:
            print("CREATE failed: already exists")
            return

        self.log("BEGIN CREATE " + path)

        alloc = self.allocate(size)
        if alloc is None:
            print("CREATE failed: no space or allocation failed")
            return

        inode_num = self.next_inode
        self.next_inode += 1

        parent["children"][name] = {
            "type": "file",
            "inode": inode_num,
            "size": size,
            "alloc": alloc,
            "links": 1
        }

        self.log("COMMIT CREATE " + path)

    def delete(self, path):
        parent, name = self.get_parent_dir(path)
        if parent is None or name not in parent["children"]:
            print("DELETE failed:", path)
            return

        node = parent["children"][name]

        if node["type"] == "dir":
            if len(node["children"]) > 0:
                print("DELETE failed: directory not empty")
                return
            self.log("BEGIN DELETE DIR " + path)
            del parent["children"][name]
            self.log("COMMIT DELETE DIR " + path)
            return

        if node["type"] == "softlink":
            self.log("BEGIN DELETE SOFTLINK " + path)
            del parent["children"][name]
            self.log("COMMIT DELETE SOFTLINK " + path)
            return

        self.log("BEGIN DELETE FILE " + path)
        self.log("step 1 remove directory entry")
        self.log("step 2 release inode if last link")
        self.log("step 3 return blocks to free list")

        node["links"] -= 1

        if node["links"] <= 0:
            self.free_alloc(node["alloc"])

        del parent["children"][name]
        self.log("COMMIT DELETE FILE " + path)

    def open_file(self, path):
        node = self.resolve_path(path)
        if node is None or node["type"] != "file":
            print("OPEN failed:", path)
            return
        self.open_files.add(node["inode"])

        if self.method == "inode":
            self.inode_cache.add(node["inode"])

    def close_file(self, path):
        node = self.resolve_path(path)
        if node is None or node["type"] != "file":
            print("CLOSE failed:", path)
            return

        if node["inode"] in self.open_files:
            self.open_files.remove(node["inode"])

        if self.method == "inode" and node["inode"] in self.inode_cache:
            self.inode_cache.remove(node["inode"])

    def read_file(self, path):
        node = self.resolve_path(path)
        if node is None or node["type"] != "file":
            print("READ failed:", path)
            return
        print("File blocks:", self.get_blocks(node["alloc"]))

    def write_file(self, path, new_size):
        node = self.resolve_path(path)
        if node is None or node["type"] != "file":
            print("WRITE failed:", path)
            return

        self.log("BEGIN WRITE " + path)

        old_alloc = node["alloc"]
        old_size = node["size"]

        self.free_alloc(old_alloc)
        new_alloc = self.allocate(new_size)

        if new_alloc is None:
            # rollback
            rollback = self.allocate(old_size)
            node["alloc"] = rollback
            node["size"] = old_size
            print("WRITE failed: allocation failed")
            return

        node["alloc"] = new_alloc
        node["size"] = new_size

        self.log("COMMIT WRITE " + path)

    # -----------------------------
    # links
    # -----------------------------
    def hard_link(self, src, dst):
        src_node = self.resolve_path(src)
        if src_node is None or src_node["type"] != "file":
            print("LINKH failed")
            return

        parent, name = self.get_parent_dir(dst)
        if parent is None:
            print("LINKH failed")
            return
        if name in parent["children"]:
            print("LINKH failed: destination exists")
            return

        self.log("BEGIN LINKH " + src + " " + dst)

        src_node["links"] += 1
        parent["children"][name] = src_node

        self.log("COMMIT LINKH " + src + " " + dst)

    def soft_link(self, src, dst):
        parent, name = self.get_parent_dir(dst)
        if parent is None:
            print("LINKS failed")
            return
        if name in parent["children"]:
            print("LINKS failed: destination exists")
            return

        self.log("BEGIN LINKS " + src + " " + dst)
        parent["children"][name] = {
            "type": "softlink",
            "target": src
        }
        self.log("COMMIT LINKS " + src + " " + dst)

    # -----------------------------
    # stats
    # -----------------------------
    def contiguous_fragmentation(self):
        free_runs = []
        count = 0

        for b in self.free_blocks:
            if b:
                count += 1
            else:
                if count > 0:
                    free_runs.append(count)
                count = 0

        if count > 0:
            free_runs.append(count)

        total_free = sum(free_runs)
        if total_free == 0:
            return 0.0, 0, 0

        largest = max(free_runs)
        frag = 1 - (largest / total_free)
        return frag, largest, len(free_runs)

    def stats(self):
        used = self.total_blocks - sum(self.free_blocks)
        free = sum(self.free_blocks)

        print("Allocation method:", self.method)
        print("Used blocks:", used)
        print("Free blocks:", free)

        if self.method == "contiguous":
            frag, largest, runs = self.contiguous_fragmentation()
            print("Largest free block run:", largest)
            print("Number of free runs:", runs)
            print("External fragmentation:", round(frag, 4))

        elif self.method == "fat":
            fat_memory = self.total_blocks * 4
            print("FAT entries in memory:", self.total_blocks)
            print("Estimated FAT memory overhead:", fat_memory, "bytes")

        elif self.method == "inode":
            inode_memory = len(self.inode_cache) * 128
            print("Open i-nodes in memory:", len(self.inode_cache))
            print("Estimated i-node memory overhead:", inode_memory, "bytes")
            print("Direct pointers per inode:", self.direct_limit)
            print("Indirect pointer capacity:", self.indirect_limit)

    # -----------------------------
    # display
    # -----------------------------
    def ls(self, path):
        node = self.resolve_path(path)
        if node is None or node["type"] != "dir":
            print("LS failed")
            return

        for name in node["children"]:
            child = node["children"][name]
            if child["type"] == "dir":
                print(name + "/")
            elif child["type"] == "softlink":
                print(name + "@ -> " + child["target"])
            else:
                print(name, "[inode =", child["inode"], ", links =", child["links"], "]")

    def print_tree(self, node=None, level=0, name="/"):
        if node is None:
            node = self.fs

        print("  " * level + name)

        if node["type"] == "dir":
            for child_name, child_node in node["children"].items():
                if child_node["type"] == "dir":
                    self.print_tree(child_node, level + 1, child_name + "/")
                elif child_node["type"] == "softlink":
                    print("  " * (level + 1) + child_name + "@ -> " + child_node["target"])
                else:
                    print("  " * (level + 1) + child_name +
                          " [inode=" + str(child_node["inode"]) +
                          ", blocks=" + str(child_node["size"]) +
                          ", links=" + str(child_node["links"]) + "]")

    def show_journal(self):
        for x in self.journal:
            print(x)

    # -----------------------------
    # workload
    # -----------------------------
    def run_command(self, line):
        line = line.strip()
        if line == "" or line.startswith("#"):
            return

        parts = line.split()
        cmd = parts[0].upper()

        if cmd == "MKDIR":
            self.mkdir(parts[1])

        elif cmd == "CREATE":
            self.create(parts[1], int(parts[2]))

        elif cmd == "DELETE":
            self.delete(parts[1])

        elif cmd == "OPEN":
            self.open_file(parts[1])

        elif cmd == "CLOSE":
            self.close_file(parts[1])

        elif cmd == "READ":
            self.read_file(parts[1])

        elif cmd == "WRITE":
            self.write_file(parts[1], int(parts[2]))

        elif cmd == "LINKH":
            self.hard_link(parts[1], parts[2])

        elif cmd == "LINKS":
            self.soft_link(parts[1], parts[2])

        elif cmd == "LS":
            self.ls(parts[1])

        elif cmd == "TREE":
            self.print_tree()

        elif cmd == "STATS":
            self.stats()

        elif cmd == "JOURNAL":
            self.show_journal()

        else:
            print("Unknown command:", line)

    def run_workload(self, filename):
        with open(filename, "r") as f:
            for line in f:
                self.run_command(line)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--method", required=True, choices=["contiguous", "fat", "inode"])
    parser.add_argument("--blocks", type=int, default=64)
    parser.add_argument("--workload", required=False)

    args = parser.parse_args()

    sim = FileSystemSimulator(args.method, args.blocks)

    if args.workload:
        sim.run_workload(args.workload)
    else:
        print("Interactive mode. Type EXIT to stop.")
        while True:
            line = input("> ")
            if line.upper() == "EXIT":
                break
            sim.run_command(line)


if __name__ == "__main__":
    main()