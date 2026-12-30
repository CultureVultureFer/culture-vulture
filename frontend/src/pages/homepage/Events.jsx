import { useNavigate } from "react-router";
import "./Events.css";
import InfiniteScroll from "react-infinite-scroll-component";
import { Spinner } from "@material-tailwind/react";

function getEventsFromPages(pages) {
  if (!pages) return [];
  const seen = new Set();
  return pages.reduce((acc, page) => {
    for (const event of page?.data?.results ?? []) {
      if (!seen.has(event.event_id)) {
        seen.add(event.event_id);
        acc.push(event);
      }
    }
    return acc;
  }, []);
}

const LoadingSpinner = () => (
  <div className="flex w-full justify-center col-span-3">
    <Spinner className="h-13 w-13"></Spinner>
  </div>
);

function Events({
  isError,
  isLoading,
  error,
  data,
  fetchNextPage,
  hasNextPage,
}) {
  const navigate = useNavigate();
  const events = getEventsFromPages(data?.pages); // Could take a bit of time? Whole data chanes so on big numebrs could take a bit of time?

  if (isLoading) {
    return <LoadingSpinner />;
  }
  if (isError) {
    const message = error.response?.data?.error ?? error.message;
    return <p>Error: {message}</p>;
  }
  return (
    <InfiniteScroll
      dataLength={events.length}
      next={fetchNextPage}
      hasMore={hasNextPage}
      loader={<LoadingSpinner />}
      className="evdiv1"
    >
      {events.map((event) => {
        return (
          <div className="evdiv2" key={event.event_id}>
            <h2>{event.event_name}</h2>

            {/*<p>{event.event_description}</p>*/}

            <p>
              <strong>Date: </strong>
              {new Date(event.start).toLocaleDateString()}
            </p>

            <p>
              <strong>Location: </strong>
              {event.location}
            </p>

            <p>
              <strong>Price: </strong>
              {event.entry_price !== null ? (
                <>
                  {event.entry_price} {event.price_currency}
                </>
              ) : (
                "Price unknown"
              )}
            </p>
            <button
              className="buttons"
              onClick={() => navigate(`/events/${event.event_id}`)}
            >
              Show details
            </button>
          </div>
        );
      })}
    </InfiniteScroll>
  );
}

export default Events;
