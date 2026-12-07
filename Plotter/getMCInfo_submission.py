"""
Prepare slurm jobs that sum the GenFilterInfo weights of MiniAOD files (worker: getMCInfo_job.py).

Files are listed with Sample.getFileList, so json entries of type
  "dataset"     -> DAS file list, read via root://eos.grid.vbc.ac.at/ (phys03) or cms-xrd-global
  "logical_dir" -> XRootD listing via root://eos.grid.vbc.ac.at/
  "dir"         -> a dir under /eos/vbc/experiments/cms/ is listed and read via XRootD as well (never via FUSE)
Run inside cmssw-el8 with cmsenv (needs the XRootD python module). sbatch is not available in the
container, so this writes a jobs file (one chunk per line) and prints the submit_el8_cbe command
to run on the host from inside the CMSSW area.

Usage:
  python3 getMCInfo_submission.py --json stop_1718_miniaod.json --label CustomMiniAOD \
      --samples stop_2017,stop_2018 --outDir <dir> --files-per-job 20
"""
import argparse
import json
import os

import SoftDisplacedVertices.Samples.Samples as s

EOS_FUSE_PREFIX = "/eos/vbc/experiments/cms"


def chunk_list(items, n):
    for i in range(0, len(items), n):
        yield items[i:i + n]


def collect_root_files(sp, label):
    """sorted xrootd URLs of the sample's ROOT files"""
    # a FUSE dir on EOS is read through the redirector instead
    if label in sp.dirs and sp.dirs[label].startswith(EOS_FUSE_PREFIX + "/"):
        sp.setEOSDirs(label, sp.dirs.pop(label)[len(EOS_FUSE_PREFIX):])
    root_files = sp.getFileList(label, "")
    assert all(f.startswith("root://") for f in root_files), (sp.name, root_files[:3])
    return sorted(root_files)


def main():
    jsondir = os.path.join(os.environ["CMSSW_BASE"], "src/SoftDisplacedVertices/Samples/json")
    parser = argparse.ArgumentParser()
    parser.add_argument("--json", required=True, help="json file name in Samples/json")
    parser.add_argument("--label", default="CustomMiniAOD", help="label in the json, e.g. CustomMiniAOD_v3")
    parser.add_argument("--samples", required=True, help="comma-separated Samples.py list names, e.g. stop_2017,stop_2018")
    parser.add_argument("--outDir", required=True)
    parser.add_argument("--files-per-job", type=int, required=True)
    parser.add_argument("--worker", default=os.path.join(os.environ["CMSSW_BASE"], "src/SoftDisplacedVertices/Plotter/getMCInfo_job.py"))
    parser.add_argument("--proxy", default=os.environ.get("X509_USER_PROXY", "/users/ang.li/private/.proxy"))
    parser.add_argument("--jobs-file", default=None, help="default: <outDir>/jobs_getMCInfo.sh")
    args = parser.parse_args()

    os.environ.setdefault("X509_USER_PROXY", args.proxy)  # dasgoclient needs it
    os.makedirs(args.outDir, exist_ok=True)
    filelist_base_dir = os.path.join(args.outDir, "filelists")
    os.makedirs(filelist_base_dir, exist_ok=True)
    jobs_file = args.jobs_file or os.path.join(args.outDir, "jobs_getMCInfo.sh")

    json_path = os.path.join(jsondir, args.json)
    with open(json_path) as f:
        label_entries = json.load(f)[args.label]
    in_json = set()
    for block in ("dataset", "dir", "logical_dir"):
        in_json |= set(label_entries.get(block, {}))

    input_samples = [sp for lst in args.samples.split(",") for sp in getattr(s, lst) if sp.name in in_json]
    print(f"{len(input_samples)} samples of {args.samples} are in {args.json} [{args.label}]")
    s.loadData(input_samples, json_path, args.label)

    total_jobs = 0
    job_dict = {}
    with open(jobs_file, "w") as jf:
        for sp in input_samples:
            root_files = collect_root_files(sp, args.label)
            if len(root_files) == 0:
                print(f"[skip] {sp.name}: no ROOT files found")
                continue

            sample_filelist_dir = os.path.join(filelist_base_dir, sp.name)
            os.makedirs(sample_filelist_dir, exist_ok=True)

            for job_index, chunk in enumerate(chunk_list(root_files, args.files_per_job)):
                filelist_path = os.path.join(sample_filelist_dir, f"chunk_{job_index:05d}.txt")
                with open(filelist_path, "w") as f:
                    for file_path in chunk:
                        f.write(file_path + "\n")

                command = (
                    f"export X509_USER_PROXY={args.proxy};"
                    f"python3 -u {args.worker} --sample {sp.name} --filelist {filelist_path} "
                    f"--outDir {args.outDir} --job-index {job_index}"
                )
                jf.write(command + "\n")
                job_dict[f"{sp.name}_chunk_{job_index:05d}"] = {
                    "sample": sp.name,
                    "chunk": job_index,
                    "command": command,
                    "filelist": filelist_path,
                    "n_files": len(chunk),
                }
                total_jobs += 1

            print(f"[prepared] {sp.name}: {len(root_files)} files")

    out_json_path = os.path.join(args.outDir, "jobs.json")
    with open(out_json_path, "w") as f:
        json.dump(job_dict, f, indent=2)

    print(f"\nTotal jobs: {total_jobs}, written to {jobs_file} (details in {out_json_path})")
    print("Submit on the host from inside the CMSSW area, e.g.:")
    print(f"  submit_el8_cbe --title=sumW --json={os.path.join(args.outDir, 'job_ids.json')} {jobs_file}")


if __name__ == "__main__":
    main()
