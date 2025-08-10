
import os
import time
import requests
import xml.etree.ElementTree as ET
import pandas as pd
from tqdm import tqdm

class PubMedFetcher:
    def __init__(self, email=None, api_key=None):
        self.email = email or os.getenv("NCBI_EMAIL")
        self.api_key = api_key or os.getenv("NCBI_API_KEY")
        self.base_url = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/"
        self.query = """("Leukemia Inhibitory Factor") AND 
                        (e. coli OR Escherichia coli OR bacteria* OR fermentation) AND 
                        (express* OR produc* OR yield OR solub* OR activ* OR cloning OR purif* 
                        OR stab* OR protein OR synth* OR vector OR construct OR plasmid OR codon)"""
        self.batch_size = 200

    def fetch_articles_by_year(self, start_year=2000, end_year=2024):
        all_articles = []
        for year in range(start_year, end_year + 1):
            print(f"🔍 Searching PubMed for year {year}...")
            query = f"({self.query}) AND ({year}[PDAT])"
            meta = self._search(query)
            if meta["count"] == 0:
                continue
            yearly_articles = self._fetch(meta["webenv"], meta["query_key"], meta["count"])
            all_articles.extend(yearly_articles)
        return pd.DataFrame(all_articles)

    def _search(self, query):
        params = {
            "db": "pubmed",
            "term": query,
            "retmax": 0,
            "usehistory": "y",
            "retmode": "xml",
            "email": self.email,
            "api_key": self.api_key
        }
        r = requests.get(self.base_url + "esearch.fcgi", params=params)
        r.raise_for_status()
        root = ET.fromstring(r.text)
        return {
            "count": int(root.findtext("Count")),
            "webenv": root.findtext("WebEnv"),
            "query_key": root.findtext("QueryKey")
        }

    def _fetch(self, webenv, query_key, count):
        records = []
        for start in tqdm(range(0, count, self.batch_size), desc="Fetching records"):
            params = {
                "db": "pubmed",
                "query_key": query_key,
                "WebEnv": webenv,
                "retstart": start,
                "retmax": self.batch_size,
                "retmode": "xml",
                "email": self.email,
                "api_key": self.api_key
            }
            r = requests.get(self.base_url + "efetch.fcgi", params=params)
            r.raise_for_status()
            root = ET.fromstring(r.content)

            for article in root.findall(".//PubmedArticle"):
                try:
                    pmid = article.findtext(".//PMID") or "N/A"
                    title_elem = article.find(".//ArticleTitle")
                    title = ET.tostring(title_elem, encoding="unicode", method="text").strip() if title_elem is not None else "N/A"
                    abstract_elems = article.findall(".//AbstractText")
                    abstract = " ".join(
                        ET.tostring(a, encoding="unicode", method="text").strip()
                        for a in abstract_elems if a is not None
                    ) or "Abstract not available"
                    journal = article.findtext(".//Journal/Title") or "N/A"
                    pub_year = article.findtext(".//PubDate/Year") or "N/A"
                    doi = article.findtext(".//ArticleId[@IdType='doi']") or "N/A"

                    authors = []
                    for author in article.findall(".//Author"):
                        fname = author.findtext("ForeName") or ""
                        lname = author.findtext("LastName") or ""
                        full = f"{fname} {lname}".strip()
                        if full:
                            authors.append(full)

                    pmcid = article.findtext(".//ArticleId[@IdType='pmc']")
                    free_full_text = "Yes" if pmcid else "No"

                    records.append({
                        "PMID": pmid,
                        "Title": title,
                        "Abstract": abstract,
                        "Journal": journal,
                        "Publication Year": pub_year,
                        "DOI": doi,
                        "Authors": "; ".join(authors),
                        "PubMed Link": f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/",
                        "Free Full Text": free_full_text
                    })

                except Exception as e:
                    print(f"⚠️ Error parsing article: {e}")
            time.sleep(1)
        return records
