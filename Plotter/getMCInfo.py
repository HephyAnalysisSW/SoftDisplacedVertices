# Usage:
# python3 getMCInfo.py --sample_version CustomMiniAOD_v3 --json Signal_CentralProduction.json --samples stop_2017,stop_2018 --outDir ./
# Files are listed with Sample.getFileList and read via XRootD (a dir under /eos/vbc/experiments/cms/ is read through the redirector, not FUSE).


from DataFormats.FWLite import Lumis, Handle
import os
import fnmatch
import yaml,json
import SoftDisplacedVertices.Samples.Samples as s

EOS_FUSE_PREFIX = "/eos/vbc/experiments/cms"

def get_root_files(sp, sample_version):
    """xrootd URLs of the sample's ROOT files"""
    if sample_version in sp.dirs and sp.dirs[sample_version].startswith(EOS_FUSE_PREFIX + "/"):
        sp.setEOSDirs(sample_version, sp.dirs.pop(sample_version)[len(EOS_FUSE_PREFIX):])
    return sorted(sp.getFileList(sample_version, ""))


def get_metadata(ss, sample_version):
    """
    Gets sum of event weights for each ROOT file in each subdirectory.
    Creates a metadata.yaml file.
    """
    yaml_dict = dict()
    json_dict = dict()
    json_dict['totalsumWeights'] = dict()
    
    for sp in ss:
      root_files = get_root_files(sp, sample_version)

      yaml_dict[sp.name] = {'totalsumWeights': None,
                         'totalsumPassWeights': None,
                         'files': []}
      print('sp.name: ', sp.name)
      print('n files: ', len(root_files))
      filename_list = []
      sumPassWeights = []
      sumWeights = []
      for file_path in root_files:
        filename = os.path.basename(file_path)
        filename_list.append(filename)
        lumis = Lumis(file_path)
        lumisumWeights = []
        lumisumPassWeights = []
        for lumi in lumis:
            handle = Handle("GenFilterInfo")
            lumi.getByLabel('genFilterEfficiencyProducer', handle)
            GenFilterInfo = handle.product()
            lumisumWeights.append(GenFilterInfo.sumWeights())
            lumisumPassWeights.append(GenFilterInfo.sumPassWeights())

        sumWeights.append(sum(lumisumWeights))
        sumPassWeights.append(sum(lumisumPassWeights))

        yaml_dict[sp.name]['files'].append({'filename': filename,
                                         'sumWeights': sum(lumisumWeights),
                                         'sumPassWeights': sum(lumisumPassWeights)})

        if lumis._tfile:
          lumis._tfile.Close()

        
      totalsumWeights = sum(sumWeights)
      totalsumPassWeights = sum(sumPassWeights)

      yaml_dict[sp.name]['totalsumWeights'] = totalsumWeights
      yaml_dict[sp.name]['totalsumPassWeights'] = totalsumPassWeights
      json_dict['totalsumWeights'][sp.name] = totalsumWeights

      if not yaml_dict[sp.name]['files']:
          yaml_dict.pop(sp.name)


    with open(args.outDir+'/metadata_'+sample_version+'.yaml', 'w') as outfile:
        yaml.safe_dump(yaml_dict, outfile, default_flow_style=False)
        
    with open(args.outDir+'/metadata_'+sample_version+'.json', 'w') as outfile:
        json.dump(json_dict, outfile)

def get_metadata_dir(directory, outFileName):
    """
    Gets sum of event weights for each ROOT file in each subdirectory.
    Creates a metadata.yaml file.
    """
    yaml_dict = dict()
    json_dict = dict()
    json_dict['totalsumWeights'] = dict()
    
    for root, dirnames, filenames in os.walk(directory):
        filename_list = []
        sumPassWeights = []
        sumWeights = []
        yaml_dict[root] = {'totalsumWeights': None,
                           'totalsumPassWeights': None,
                           'files': []}

        
        for filename in fnmatch.filter(filenames, '*.root'):
            print(filename)
            filename_list.append(filename)
            file_path = os.path.join(root, filename)
            lumis = Lumis(file_path)
            lumisumWeights = []
            lumisumPassWeights = []
            for lumi in lumis:
                handle = Handle("GenFilterInfo")
                lumi.getByLabel('genFilterEfficiencyProducer', handle)
                GenFilterInfo = handle.product()
                lumisumWeights.append(GenFilterInfo.sumWeights())
                lumisumPassWeights.append(GenFilterInfo.sumPassWeights())
            
            sumWeights.append(sum(lumisumWeights))
            sumPassWeights.append(sum(lumisumPassWeights))

            yaml_dict[root]['files'].append({'filename': filename,
                                             'sumWeights': sum(lumisumWeights),
                                             'sumPassWeights': sum(lumisumPassWeights)})

        
        totalsumWeights = sum(sumWeights)
        totalsumPassWeights = sum(sumPassWeights)

        yaml_dict[root]['totalsumWeights'] = totalsumWeights
        yaml_dict[root]['totalsumPassWeights'] = totalsumPassWeights
        json_dict['totalsumWeights'][root] = totalsumWeights

        if not yaml_dict[root]['files']:
            yaml_dict.pop(root)


    with open(os.path.join(args.outDir,outFileName), 'w') as outfile:
        yaml.safe_dump(yaml_dict, outfile, default_flow_style=False)
        


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description='Get GenFilterInfo metadata.')
    parser.add_argument('--sample_version')
    parser.add_argument('--outDir')
    parser.add_argument('--json')
    parser.add_argument('--samples', default='stop_2017,c1n2_2017', help='comma-separated Samples.py list names')
    args = parser.parse_args()
    if not os.path.exists(args.outDir):
      os.makedirs(args.outDir)
    #input_samples = s.c1n2_2018
    #input_samples = [s.stop_2018[0],s.stop_2018[2]]
    json_path = os.path.join(os.environ['CMSSW_BASE'],'src/SoftDisplacedVertices/Samples/json/{}'.format(args.json))
    with open(json_path) as fj:
      entries = json.load(fj)[args.sample_version]
    in_json = set(entries.get('dataset', {})) | set(entries.get('dir', {})) | set(entries.get('logical_dir', {}))
    input_samples = [sp for lst in args.samples.split(',') for sp in getattr(s, lst) if sp.name in in_json]
    #input_samples = [s.C1N2_M1000_988_ct200_2018]
    s.loadData(input_samples,json_path,args.sample_version)
    get_metadata(input_samples,args.sample_version)
