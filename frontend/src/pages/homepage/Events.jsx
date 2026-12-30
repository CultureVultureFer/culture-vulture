import { useNavigate } from "react-router";
import "./Events.css";
import InfiniteScroll from "react-infinite-scroll-component";

export function getEventsFromPages(pages) {
  const events = pages?.reduce(
    (prev, page) => prev.concat(page.data.results),
    [],
  );
  return events ?? [];
}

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
    return <p>Loading...</p>;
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
      isLoading={isLoading}
      loader={<p>Loading...</p>}
      scrollableTarget="scrollableDiv"
      className="evdiv1"
    >
      {getEventsFromPages(data?.pages).map((event) => {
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
