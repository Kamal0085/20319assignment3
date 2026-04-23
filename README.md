Assignment 3 

This program simulates three file allocation methods used in operating systems:

1. Contiguous allocation
2. FAT allocation
3. I-node allocation

It also supports:
- hierarchical directories
- hard links
- soft links
- journaling
- file operations like create, delete, open, close, read, and write

How to Run
----------

Python 3.x

Save the code in a file called:

    filesystem_simulator.py

Then run it like this:

    python filesystem_simulator.py --method contiguous --blocks 64 --workload workload.txt
    python filesystem_simulator.py --method fat --blocks 64 --workload workload.txt
    python filesystem_simulator.py --method inode --blocks 64 --workload workload.txt

You can also run it in interactive mode without a workload file:

    python filesystem_simulator.py --method contiguous --blocks 64

Commands Supported
------------------
The simulator can read these commands:

    MKDIR <path>
    CREATE <path> <size>
    DELETE <path>
    OPEN <path>
    CLOSE <path>
    READ <path>
    WRITE <path> <new_size>
    LINKH <source> <destination>
    LINKS <source> <destination>
    LS <path>
    TREE
    STATS
    JOURNAL

Example Workload
----------------
Example of a workload.txt file:

    MKDIR /docs
    MKDIR /links
    CREATE /docs/file1 5
    CREATE /docs/file2 3
    READ /docs/file1
    LINKH /docs/file1 /links/file1_hard
    LINKS /docs/file1 /links/file1_soft
    TREE
    DELETE /docs/file1
    TREE
    STATS
    JOURNAL

How It Works
------------
1. Contiguous Allocation
   - Each file gets a continuous group of blocks.
   - Fast to read.
   - Can suffer from external fragmentation.

2. FAT Allocation
   - Blocks do not need to be next to each other.
   - Uses a file allocation table stored in memory.
   - The whole table must stay in memory.

3. I-node Allocation
   - Each file has an i-node with block addresses.
   - Only open file i-nodes are stored in memory in this simulation.
   - Uses direct pointers and one indirect pointer block.

Links
-----
Hard Link:
- another directory entry points to the same file
- file stays alive until all hard links are deleted

Soft Link:
- stores the path of the target file
- if the target file is deleted, the soft link becomes broken

Journaling
----------
Before doing important operations, the simulator writes a simple log entry.
For delete, it logs:
1. remove directory entry
2. remove inode if needed
3. free the disk blocks