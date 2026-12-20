from .ashby import AshbyAdapter
from .breezy import BreezyAdapter
from .greenhouse import GreenhouseAdapter
from .himalayas import HimalayasAdapter
from .jobicy import JobicyAdapter
from .jazzhr import JazzHRAdapter
from .jsonld import JsonLdAdapter
from .lever import LeverAdapter
from .personio import PersonioAdapter
from .recruitee import RecruiteeAdapter
from .publicfeeds import PublicFeedsAdapter
from .remoteok import RemoteOkAdapter
from .serpapi_google import SerpApiGoogleAdapter
from .remotive import RemotiveAdapter
from .smartrecruiters import SmartRecruitersAdapter
from .teamtailor import TeamtailorAdapter
from .weworkremotely import WeWorkRemotelyAdapter
from .wordpressjobs import WordPressJobsAdapter
from .workable import WorkableAdapter

ADAPTERS = {
    "ashby": AshbyAdapter(),
    "breezy": BreezyAdapter(),
    "greenhouse": GreenhouseAdapter(),
    "himalayas": HimalayasAdapter(),
    "jobicy": JobicyAdapter(),
    "jazzhr": JazzHRAdapter(),
    "jsonld": JsonLdAdapter(),
    "lever": LeverAdapter(),
    "personio": PersonioAdapter(),
    "recruitee": RecruiteeAdapter(),
    "publicfeeds": PublicFeedsAdapter(),
    "remoteok": RemoteOkAdapter(),
    "serpapi_google": SerpApiGoogleAdapter(),
    "remotive": RemotiveAdapter(),
    "smartrecruiters": SmartRecruitersAdapter(),
    "teamtailor": TeamtailorAdapter(),
    "weworkremotely": WeWorkRemotelyAdapter(),
    "wordpressjobs": WordPressJobsAdapter(),
    "workable": WorkableAdapter(),
}

__all__ = ["ADAPTERS"]
