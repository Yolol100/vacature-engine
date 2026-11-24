import unittest
from scripts.public_listing_recheck import ROUTES, page_url, recheck


def hub(page, total, ids, next_page=None):
    return (f'<div>Showing: {total} filtered jobs</div>' + ''.join(f'<a class="card-job-find-list__link" href="/jobs/{i:024x}">Job</a>' for i in ids) + (f'<a aria-label="Go to next page" href="/jobs?sorting=newJobs&page={next_page}">Next</a>' if next_page else '')).encode()


def row(source_id):
    return {'source_id': source_id, 'base_url': ROUTES[source_id], 'status': 'active'}


class ListingTests(unittest.TestCase):
    def test_complete_hub(self):
        pages = {page_url('the-hub',1):hub(1,16,range(15),2), page_url('the-hub',2):hub(2,16,[15])}
        report = recheck(row('the-hub'), pages.__getitem__)
        self.assertEqual(report['records_observed'],16)
        self.assertTrue(report['pagination_complete'])
        self.assertFalse(report['role_review_complete'])
        self.assertFalse(report['register_written'])

    def test_duplicate_or_changed_total_fails(self):
        for last in (hub(2,16,[0]), hub(2,17,[15]), hub(2,16,[15],3)):
            pages={page_url('the-hub',1):hub(1,16,range(15),2),page_url('the-hub',2):last}
            with self.assertRaises(ValueError):recheck(row('the-hub'), pages.__getitem__)

    def test_missing_next_or_budget_fails(self):
        for body,budget in ((hub(1,16,range(15)),40),(hub(1,16,range(15),2),1)):
            with self.assertRaises(ValueError):recheck(row('the-hub'), lambda _:body,max_pages=budget)

    def test_inactive_and_changed_url_never_fetch(self):
        for bad in ({**row('the-hub'),'status':'retired'},{**row('the-hub'),'base_url':'https://other.example/'}):
            with self.assertRaises(ValueError):recheck(bad,lambda _:self.fail('unexpected request'))

    def test_changed_first_page_fails(self):
        data=iter([hub(1,1,[1]),hub(1,1,[2])])
        with self.assertRaises(ValueError):recheck(row('the-hub'),lambda _:next(data))

    def test_undutchables_onclick_pagination(self):
        def body(page,ids):
            links=''.join(f'<a href="https://undutchables.nl/vacancies/job-{i}">Job</a>' for i in ids)
            controls='<div class="paginate_item">'+str(page)+'</div>'
            if page==1:
                controls+='<div class="paginate_item" onclick="location.href=\'https://undutchables.nl/vacancies/p2\'">2</div><div class="paginate_item" onclick="location.href=\'https://undutchables.nl/vacancies/p2\'">Next</div>'
            else:controls+='<div class="paginate_item" onclick="location.href=\'https://undutchables.nl/vacancies\'">1</div>'
            return (links+controls).encode()
        pages={page_url('undutchables',1):body(1,range(24)),page_url('undutchables',2):body(2,[24,25])}
        self.assertEqual(recheck(row('undutchables'),pages.__getitem__)['records_observed'],26)


if __name__=='__main__':unittest.main()
