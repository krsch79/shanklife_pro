#!/usr/bin/env python3
"""Build/verify a compact candidate from a verified OFFLINE backup, never in place."""
import argparse,json,os,sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--source',type=Path,required=True)
    parser.add_argument('--candidate',type=Path,required=True)
    parser.add_argument('--report',type=Path,required=True)
    args=parser.parse_args();os.umask(0o077)
    assert args.source.resolve()!=ROOT/'instance'/'shanklife_pro.db','Use an offline backup, never the live application DB'
    from services.trackman_compaction import compact_database
    report=compact_database(args.source,args.candidate,progress=lambda value:print(json.dumps(value),flush=True))
    args.report.write_text(json.dumps(report,indent=2));args.report.chmod(0o600)

if __name__=='__main__':main()
