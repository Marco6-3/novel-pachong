import ssl

from lncrawl.cloudscraper import CipherSuiteAdapter, CloudScraper

scraper = CloudScraper()
scraper.verify = False
ssl_context = ssl.create_default_context()
ssl_context.check_hostname = False
ssl_context.verify_mode = ssl.CERT_NONE
adapter = CipherSuiteAdapter(ssl_context=ssl_context)
scraper.mount("https://", adapter)

print(
    f"adapter poolmanager connection_pool_kw ssl_context id={id(adapter.poolmanager.connection_pool_kw.get('ssl_context'))}, check_hostname={adapter.poolmanager.connection_pool_kw.get('ssl_context').check_hostname}"
)

# Get the pool that will be used
pool = adapter.poolmanager.connection_from_url("https://ixdzs8.tw/")
print(
    f"pool conn_kw ssl_context id={id(pool.conn_kw.get('ssl_context'))}, check_hostname={pool.conn_kw.get('ssl_context').check_hostname}"
)
