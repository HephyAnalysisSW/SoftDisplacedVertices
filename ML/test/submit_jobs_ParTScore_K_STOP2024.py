#!/usr/bin/env python

import os
import json
import uuid
import shutil
import argparse
from XRootD import client
import SoftDisplacedVertices.Samples.Samples as s

parser = argparse.ArgumentParser(description="Prepare ParTScore_K nano_postproc jobs of the STOP signal grid for slurm submission")
parser.add_argument("--era", required=True, choices=["run2", "run2_v3", "c1n2_run2", "2022_2023", "2024"])
args = parser.parse_args()

input_label = "CustomNanoAOD"
version = "ParTScore_K"
eos_redirector = "root://eos.grid.vbc.ac.at/"
# outputs are uploaded to /eos/vbc/group via WebDAV (xrdcp writes there are refused by the quota, see upload_webdav.sh)
eos_basedir = "/eos/vbc/group/cms/ang.li/NanoAOD_{0}/".format(version)
scratch_basedir = os.path.join(os.environ["SCRATCHDIR"], "SoftDV/NanoAOD_{0}/".format(version))
upload_script = os.path.join(os.environ["CMSSW_BASE"], "src/SoftDisplacedVertices/ML/test/upload_webdav.sh")
proxy = "/users/ang.li/private/.proxy"
# dasgoclient (file listing of the Run3 data samples) needs the proxy at submission time as well
os.environ.setdefault("X509_USER_PROXY", proxy)
# input files of one sample are grouped into jobs of at most this total size (an era can override it)
max_input_bytes_per_job = 10e9
jsondir = os.path.join(os.environ['CMSSW_BASE'], 'src/SoftDisplacedVertices/Samples/json')

# era -> lists of (samples, json file), postproc module, name of the jobs file copied to the input dir
# stop_2017/stop_2018 also hold the central-production grid; only the private samples are in eos_central_STOP_1718.json
private_stop_1718 = set(json.load(open(os.path.join(jsondir, "eos_central_STOP_1718.json")))[input_label]["dataset"])
# the other stop_2017/stop_2018 samples (CustomNanoAOD v3 central production), read via logical_dir (XRootD, not FUSE)
v3_stop_1718 = set(json.load(open(os.path.join(jsondir, "CustomNanoAOD_v3_centralprod_stop.json")))[input_label]["logical_dir"])
c1n2_1718 = set(json.load(open(os.path.join(jsondir, "eos_central_C1N2_1718.json")))[input_label]["dataset"])

era_config = {
    "run2": {
        "samples": [
            ([sp for sp in s.stop_2017+s.stop_2018 if sp.name in private_stop_1718], "eos_central_STOP_1718.json"),
        ],
        "module": "SoftDisplacedVertices.ML.ParTScore_K_run2",
        "jobsfile": "jobsrun2stop{}.sh",
    },
    "run2_v3": {
        "samples": [
            ([sp for sp in s.stop_2017+s.stop_2018 if sp.name in v3_stop_1718], "CustomNanoAOD_v3_centralprod_stop.json"),
        ],
        "module": "SoftDisplacedVertices.ML.ParTScore_K_run2",
        "jobsfile": "jobsrun2stopv3{}.sh",
    },
    # C1N2 2017/2018 samples of NanoAOD_C1N2_1718.json (renamed in eos_central_C1N2_1718.json); not a STOP era,
    # but it uses the same WebDAV upload. Smaller groups: these samples are up to 14 GB (~2.1 h/GB in Run2)
    "c1n2_run2": {
        "samples": [
            ([sp for sp in s.c1n2_2017+s.c1n2_2018 if sp.name in c1n2_1718], "eos_central_C1N2_1718.json"),
        ],
        "module": "SoftDisplacedVertices.ML.ParTScore_K_run2",
        "jobsfile": "jobsrun2c1n2{}.sh",
        "max_input_bytes_per_job": 6e9,
    },
    "2022_2023": {
        "samples": [
            (s.stop_2022Pre+s.stop_2022Post+s.stop_2023Pre+s.stop_2023Post, "eos_central_STOP_Run3.json"),
        ],
        "module": "SoftDisplacedVertices.ML.ParTScore_K_run3",
        "jobsfile": "jobsrun3stop{}.sh",
    },
    "2024": {
        "samples": [
            (s.stop_2024, "eos_central_STOP_2024.json"),
        ],
        "module": "SoftDisplacedVertices.ML.ParTScore_K_2024",
        "jobsfile": "jobs2024stop{}.sh",
    },
}

cfg = era_config[args.era]
jbfn = cfg["jobsfile"]
max_input_bytes_per_job = cfg.get("max_input_bytes_per_job", max_input_bytes_per_job)

input_samples = []
for samples, jsonfn in cfg["samples"]:
    s.loadData(samples, os.path.join(jsondir, jsonfn), input_label)
    input_samples += samples

xrd_fs = client.FileSystem(eos_redirector)

def fileSize(fn):
  """size in bytes, via xrootd (not the /eos FUSE mount)"""
  assert fn.startswith(eos_redirector)
  status, info = xrd_fs.stat(fn[len(eos_redirector):])
  assert status.ok, (fn, status.message)
  return info.size

def groupFiles(fns, max_bytes):
  """consecutive groups of files with total size <= max_bytes; a larger file gets its own group"""
  groups = []
  current, current_bytes = [], 0
  for fn in fns:
    size = fileSize(fn)
    if current and current_bytes + size > max_bytes:
      groups.append(current)
      current, current_bytes = [], 0
    current.append(fn)
    current_bytes += size
  if current:
    groups.append(current)
  return groups

jobf = open("jobs.sh","w")
njobs = 0

for sp in input_samples:
  targetDir = os.path.join(scratch_basedir, sp.name)
  os.makedirs(targetDir)
  eosDir = os.path.join(eos_basedir, sp.name)
  input_fns = sp.getFileList(input_label,"")
  groups = groupFiles(input_fns, max_input_bytes_per_job)
  print(sp.name, len(input_fns), "files ->", len(groups), "jobs")
  i = 0
  for group in groups:
    # one working dir per job, so jobs of the same sample on the same node don't collide
    uuid_ =  str(uuid.uuid4())
    command = "set -e;export X509_USER_PROXY=%s;" % (proxy)
    command += "mkdir /tmp/%s;" % (uuid_)
    command += "cd /tmp/%s;" %(uuid_)
    for fn in group:
      # each input file keeps its own output_<i>.root
      command += "nano_postproc.py out_%i %s -I %s ParTScoreModuleConstr;" % (i, fn, cfg["module"])
      command += "cp /tmp/%s/out_%i/*.root %s/output_%i.root;" %(uuid_,i,targetDir,i)
      command += "%s /tmp/%s/out_%i/*.root %s/output_%i.root;" %(upload_script,uuid_,i,eosDir,i)
      command += "rm -rf /tmp/%s/out_%i;" %(uuid_,i)
      i += 1
    command += "cd /tmp;rm -rf /tmp/%s;" %(uuid_)
    command += '\n'
    jobf.write(command)
    njobs += 1

jobf.close()
print("total jobs:", njobs)
inputdir = os.path.join(scratch_basedir, "input")
if not os.path.exists(inputdir):
    os.makedirs(inputdir)
ij = ''
if os.path.exists(os.path.join(inputdir,jbfn.format(ij))):
  ij=1
  while os.path.exists(os.path.join(inputdir,jbfn.format(ij))):
    ij += 1
shutil.copy2('jobs.sh',os.path.join(inputdir,jbfn.format(ij)))
