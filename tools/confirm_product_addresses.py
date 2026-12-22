"""Optional manual confirmation using the same scoped resolver as product startup."""
from ballagent import product
from ballagent.addresses import confirm, public_answer, reviewed_hosts, save


def main():
    product.configure_research();hosts=reviewed_hosts()
    if not hosts:raise SystemExit('No enabled reviewed general route. Nothing changed.')
    print('Public DNS confirmation for:',*hosts,'\nNo source requests. Never use to retry around a refusal.')
    if input('Contact the fixed TLS resolver 1.1.1.1 for these names? [y/N] ').lower()!='y':return
    addresses=confirm(hosts)
    for h,ip in addresses.items():print(h,ip)
    if input('Confirm these current addresses for a one-hour operator session? [y/N] ').lower()=='y':save(addresses)


if __name__=='__main__':main()
